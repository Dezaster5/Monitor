// Поддерживаем активный экран, пока открыта видимая страница мониторинга.
// На старых ТВ, где нет Wake Lock, пробуем локальное видео без звука.
export function keepScreenAwake() {
  let stopped = false;
  let requesting = false;
  let lock = null;
  let playing = false;
  const video = document.createElement("video");
  video.src = "/keep-awake.mp4";
  video.muted = true;
  video.loop = true;
  video.playsInline = true;
  video.setAttribute("playsinline", "");
  video.setAttribute("muted", "");
  video.setAttribute("aria-hidden", "true");
  video.className = "keep-awake-video";

  const visible = () => !stopped && document.visibilityState === "visible";

  function playFallback() {
    if (!visible() || lock || playing || !video.paused) return;
    if (!video.isConnected) document.body.appendChild(video);
    playing = true;
    Promise.resolve(video.play()).catch(() => {}).finally(() => {
      playing = false;
      if (!visible() || lock) video.pause();
    });
  }

  async function refresh() {
    if (!visible() || lock || requesting) return;
    if (!navigator.wakeLock?.request) {
      playFallback();
      return;
    }

    requesting = true;
    try {
      const acquired = await navigator.wakeLock.request("screen");
      if (!visible()) {
        await acquired.release();
        return;
      }
      if (acquired.released) {
        playFallback();
        return;
      }
      lock = acquired;
      acquired.addEventListener("release", () => {
        if (lock === acquired) {
          lock = null;
          if (visible()) playFallback();
        }
      }, { once: true });
      video.pause();
      video.remove();
    } catch {
      playFallback();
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
    const previous = lock;
    lock = null;
    previous?.release().catch(() => {});
  }

  document.addEventListener("visibilitychange", visibilityChanged);
  window.addEventListener("pointerdown", refresh);
  window.addEventListener("keydown", refresh);
  window.addEventListener("pageshow", refresh);
  const timer = window.setInterval(refresh, 30000);
  refresh();

  return () => {
    stopped = true;
    document.removeEventListener("visibilitychange", visibilityChanged);
    window.removeEventListener("pointerdown", refresh);
    window.removeEventListener("keydown", refresh);
    window.removeEventListener("pageshow", refresh);
    window.clearInterval(timer);
    lock?.release().catch(() => {});
    video.pause();
    video.remove();
  };
}
