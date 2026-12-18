from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from .models import MonitoredService, ServiceSnapshot, ServicePollLog
from .platform_api import SERVICE_ACCOUNT, clean

class PlatformReadApiTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user(SERVICE_ACCOUNT,password='synthetic-read-token')
        self.client=APIClient()
        self.source=MonitoredService.objects.create(service_id='nps',endpoint_slug='nps',name='NPS',service_type='park-table')

    def authorize(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer synthetic-read-token')

    def test_requires_dedicated_token_and_rejects_writes(self):
        path='/api/v1/platform-monitor/dashboard/'
        self.assertEqual(self.client.get(path).status_code,401)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(path).status_code,401)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer wrong')
        self.assertEqual(self.client.get(path).status_code,401)
        self.authorize()
        self.assertEqual(self.client.post(path,{}).status_code,405)

    def test_empty_source_never_returns_mock_numbers(self):
        self.authorize()
        response=self.client.get('/api/v1/platform-monitor/dashboard/')
        self.assertEqual(response.status_code,200)
        row=response.data['services'][0]
        self.assertEqual(row['status'],'no_data')
        self.assertIsNone(row['today'])
        self.assertEqual(response.data['counts']['no_data'],1)

    def test_archive_preserves_original_date_and_marks_unsplit_nps(self):
        day=timezone.localdate()-timedelta(days=3)
        ServiceSnapshot.objects.create(service=self.source,business_date=day,status='working',
            display_payload={'today':12,'week':50,'rows':[]})
        self.authorize()
        response=self.client.get('/api/v1/platform-monitor/dashboard/',{'date':day.isoformat()})
        row=response.data['services'][0]
        self.assertEqual(row['today'],12)
        self.assertTrue(response.data['historical'])
        self.assertEqual(response.data['date_labels'][-1],day.isoformat())
        self.assertIn('все опросы',row['name'])

    def test_log_filters_and_pagination_keep_http_errors(self):
        for code in (200,500,503):
            ServicePollLog.objects.create(service=self.source,started_at=timezone.now(),
                status='success' if code==200 else 'error',http_status=code,error_message='API http://example.test/?token=hidden')
        self.authorize()
        response=self.client.get('/api/v1/platform-monitor/logs/',{'status':'problem','page_size':1})
        self.assertEqual(response.data['count'],2)
        self.assertEqual(response.data['next'],2)
        self.assertNotIn('token=hidden',str(response.data))
        self.assertEqual(self.client.get('/api/v1/platform-monitor/logs/',{'date':'bad'}).status_code,400)

    def test_sensitive_fields_and_credentialed_urls_are_removed(self):
        value=clean({'guest_name':'private','nested':{'token':'secret','value':5},
            'message':'https://avatariya.bitrix24.kz/rest/user/secret/crm.deal.list'})
        self.assertEqual(value['nested'],{'value':5})
        self.assertNotIn('private',str(value))
        self.assertNotIn('/secret/',str(value))
