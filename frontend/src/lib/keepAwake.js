// На телевизорах одновременно используем Wake Lock и зацикленное видео.
export function keepScreenAwake() {
  let stopped = false;
  let requesting = false;
  let lock = null;
  let playing = false;
  let retryTimer;
  const video = document.createElement("video");
  video.src = "/keep-awake.mp4?v=2";
  video.muted = true;
  video.defaultMuted = true;
  video.loop = true;
  video.playsInline = true;
  video.preload = "auto";
  video.setAttribute("playsinline", "");
  video.setAttribute("webkit-playsinline", "");
  video.setAttribute("muted", "");
  video.setAttribute("aria-hidden", "true");
  video.tabIndex = -1;
  video.className = "keep-awake-video";

  const visible = () => !stopped && (!document.visibilityState || document.visibilityState === "visible");

  async function playVideo() {
    if (!visible() || playing || !video.paused) return;
    if (!video.isConnected) document.body.appendChild(video);
    playing = true;
    try {
      await video.play();
    } catch {
      // Если автозапуск заблокирован, повторим на следующем нажатии пульта.
    } finally {
      playing = false;
      if (!visible()) video.pause();
    }
  }

  async function refresh() {
    if (!visible()) return;
    playVideo();
    if (lock?.released) lock = null;
    if (lock || requesting || !navigator.wakeLock?.request) return;

    requesting = true;
    try {
      const acquired = await navigator.wakeLock.request("screen");
      if (!visible()) {
        await acquired.release();
        return;
      }
      if (acquired.released) {
        return;
      }
      lock = acquired;
      acquired.addEventListener("release", () => {
        if (lock === acquired) {
          lock = null;
          if (visible()) retryTimer = window.setTimeout(refresh, 1000);
        }
      }, { once: true });
    } catch {
      // Видео продолжает работать, даже если браузер отклонил Wake Lock.
    } finally {
      requesting = false;
    }
  }

  function visibilityChanged() {
    if (visible()) {
      refresh();
      return;
    }
    video.pause();
    window.clearTimeout(retryTimer);
    const previous = lock;
    lock = null;
    previous?.release().catch(() => {});
  }

  document.addEventListener("visibilitychange", visibilityChanged);
  const events = ["pointerdown", "mousedown", "touchend", "click", "keydown", "pageshow", "focus"];
  events.forEach((event) => window.addEventListener(event, refresh));
  const timer = window.setInterval(refresh, 5000);
  refresh();

  return () => {
    stopped = true;
    document.removeEventListener("visibilitychange", visibilityChanged);
    events.forEach((event) => window.removeEventListener(event, refresh));
    window.clearInterval(timer);
    window.clearTimeout(retryTimer);
    lock?.release().catch(() => {});
    video.pause();
    video.remove();
  };
}
