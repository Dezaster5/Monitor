"""Read-only integration for IT_Platform; existing TV endpoints stay unchanged."""
from copy import deepcopy
from datetime import date, timedelta
import re

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import (MonitoredService, ServiceSnapshot, ServicePollLog, ServiceIncident,
    Park, InternetLine, AccessControlServer, StatusRule)

SERVICE_ACCOUNT = 'it-platform-monitor-readonly'
HIDDEN = {'authorization','password','api_key','secret','access_token','refresh_token',
    'token','psw','phone','phone_number','guest_name','guest_phone','email','iin','first_name','last_name'}

def clean(value):
    if isinstance(value,list):
        return [clean(item) for item in value]
    if isinstance(value,dict):
        return {key:clean(item) for key,item in value.items() if key.lower() not in HIDDEN}
    if isinstance(value,str):
        return re.sub(r'https?://[^\s<>"\']*(?:/rest/|[?&](?:token|key|psw|password)=)[^\s<>"\']*', '[адрес скрыт]', value, flags=re.I)
    return value

class PlatformReadAuthentication(BaseAuthentication):
    def authenticate(self,request):
        header=get_authorization_header(request).split()
        if not header:
            return None
        if len(header)!=2 or header[0].lower()!=b'bearer':
            raise AuthenticationFailed('Неверное подключение.')
        try:
            token=header[1].decode('ascii')
        except UnicodeError:
            raise AuthenticationFailed('Неверное подключение.') from None
        user=get_user_model().objects.filter(username=SERVICE_ACCOUNT,is_active=True,
            is_staff=False,is_superuser=False).first()
        if not user or not user.check_password(token):
            raise AuthenticationFailed('Неверное подключение.')
        return user,None

    def authenticate_header(self,request):
        return 'Bearer'

def read_api(function):
    return api_view(['GET'])(authentication_classes([PlatformReadAuthentication])(
        permission_classes([IsAuthenticated])(function)))

def requested_day(request):
    raw=request.query_params.get('date')
    try:
        return date.fromisoformat(raw) if raw else timezone.localdate()
    except ValueError:
        raise ValidationError({'date':'Укажите дату ГГГГ-ММ-ДД.'}) from None

def page_response(request,query,serialize):
    try:
        page=int(request.query_params.get('page',1))
        size=int(request.query_params.get('page_size',25))
        if not 1<=page<=100000 or not 1<=size<=100: raise ValueError
    except (ValueError,TypeError):
        raise ValidationError({'page':'Некорректная страница или размер страницы.'}) from None
    count=query.count(); start=(page-1)*size
    return Response({'count':count,'page':page,'next':page+1 if start+size<count else None,
        'previous':page-1 if page>1 else None,'results':[clean(serialize(item)) for item in query[start:start+size]]})

@read_api
def dashboard(request):
    now=timezone.now(); day=requested_day(request); historical=day!=timezone.localdate(now)
    services=[]
    for source in MonitoredService.objects.all().order_by('id'):
        snapshots=ServiceSnapshot.objects.filter(service=source)
        if historical: snapshots=snapshots.filter(business_date=day)
        snapshot=snapshots.order_by('-snapshot_at').first()
        data=clean(deepcopy(snapshot.display_payload)) if snapshot and isinstance(snapshot.display_payload,dict) else {}
        data.update(id=source.pk,service_id=source.service_id,endpoint=source.endpoint_slug,
            name=source.name,type=source.service_type,unit=source.unit,is_active=source.is_active,
            poll_interval_seconds=source.poll_interval_seconds,
            last_success_at=source.last_success_at.isoformat() if source.last_success_at else None,
            last_poll_at=source.last_poll_at.isoformat() if source.last_poll_at else None,
            updated_at=snapshot.snapshot_at.isoformat() if snapshot else None,
            status=snapshot.status if snapshot else 'no_data')
        for key,value in {'today':None,'week':None,'errors':0,'rows':[],'issues':[],'stats':[],'checks':[]}.items():
            data.setdefault(key,value)
        if data['status'] not in ('working','warning','down','no_data'): data['status']='no_data'
        age=max(0,(now-snapshot.snapshot_at).total_seconds()) if snapshot else None
        data['age_seconds']=round(age) if age is not None else None
        data['stale']=bool(snapshot and not historical and (snapshot.business_date!=day or age>max(180,source.poll_interval_seconds*3)))
        unconfigured=source.config.get('mode') in ('mock','unconfigured') or 'example.local' in source.source_url
        if not snapshot or data['stale'] or (not historical and (not source.is_active or unconfigured)):
            data['status']='no_data'
            message='Данные устарели; показан последний сохранённый результат.' if data['stale'] else 'Источник не подключён или ещё не проверялся.'
            data['issues'].insert(0,{'tone':'warn','text':message})
        if not snapshot or (not historical and snapshot.business_date!=day) or unconfigured:
            data.update(today=None,week=None,rows=[],stats=[],checks=[])
        if data['status']=='down' and not data['rows']:
            data.update(today=None,week=None)
        if source.service_id=='nps' and not data.get('summary',{}).get('nps_type'):
            data['name']='NPS · все опросы'
            data['issues'].insert(0,{'tone':'info','text':'В прежнем мониторинге обычные опросы и опросы после дня рождения объединены. Здесь сохранены исходные показатели.'})
        services.append(data)
    events=[{'lvl':'down' if row.severity=='down' else 'warning','svc':row.service.name,'txt':row.message}
        for row in ServiceIncident.objects.filter(status__in=('open','acknowledged')).select_related('service').order_by('-last_seen_at')[:20]]
    return Response(clean({'generated_at':now.isoformat(),'business_date':day.isoformat(),'historical':historical,
        'date_labels':[(day-timedelta(days=6-index)).isoformat() for index in range(7)],
        'counts':{key:sum(item['status']==key for item in services) for key in ('working','warning','down','no_data')},
        'services':services,'events':events,'source':'monitor'}))

@read_api
def logs(request):
    query=ServicePollLog.objects.select_related('service').order_by('-started_at','-pk')
    if request.query_params.get('service'):
        try: query=query.filter(service_id=int(request.query_params['service']))
        except ValueError: raise ValidationError({'service':'Некорректный источник.'}) from None
    if request.query_params.get('date'): query=query.filter(started_at__date=requested_day(request))
    status=request.query_params.get('status')
    if status=='problem': query=query.exclude(status='success')
    elif status:
        if status not in ('success','warning','error','timeout'): raise ValidationError({'status':'Неизвестный результат.'})
        query=query.filter(status=status)
    return page_response(request,query,lambda row:{'id':row.pk,'service':row.service_id,'service_name':row.service.name,
        'started_at':row.started_at.isoformat(),'finished_at':row.finished_at.isoformat() if row.finished_at else None,
        'status':row.status,'http_status':row.http_status,'duration_ms':row.duration_ms,
        'error_code':row.error_code,'error_message':re.sub(r'https?://\S+','[адрес скрыт]',row.error_message)})

@read_api
def catalog(request,resource):
    definitions={
        'sources':(MonitoredService,('id','service_id','name','is_active','status','poll_interval_seconds','timeout_seconds')),
        'parks':(Park,('id','code','name','city','is_active','sort_order')),
        'lines':(InternetLine,('id','code','location_code','location_name','provider','host','is_active','last_state','sort_order','timeout_seconds')),
        'servers':(AccessControlServer,('id','park_id','base_url','is_active','timeout_seconds','last_state')),
        'status-rules':(StatusRule,('id','name','service_id','metric_key','operator','warning_value','down_value','is_active')),
    }
    if resource not in definitions: raise ValidationError({'resource':'Неизвестный справочник.'})
    model,fields=definitions[resource]
    existing={field.attname for field in model._meta.fields}
    fields=[field for field in fields if field in existing]
    query=model.objects.order_by('pk')
    def serialize(row):
        aliases={'park_id':'park','service_id':'service'} if resource in ('servers','status-rules') else {}
        return {aliases.get(field,field):getattr(row,field) for field in fields}
    return page_response(request,query,serialize)
