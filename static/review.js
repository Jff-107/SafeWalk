(() => {
  const image = document.getElementById('review-frame');
  const video = document.getElementById('review-native');
  const canvas = document.getElementById('review-chart');
  const ctx = canvas.getContext('2d');
  const seek = document.getElementById('review-seek');
  const playButton = document.getElementById('play-video');
  const controls = document.querySelectorAll('.review-controls button, .review-controls input');
  const series = {peatones_frame: '#315ee8', vehiculos_frame: '#078ca7', riesgo_alto_frame: '#c73b48'};
  let nativeMode = !video.hidden, rows = [], duration = 0, position = 0;
  let frameUrl = '', frameFps = 5, playing = false, timer = null, requestId = 0;
  let frameRequest = null;
  const fmt = time => `${String(Math.floor(time / 60)).padStart(2, '0')}:${String(Math.floor(time % 60)).padStart(2, '0')}`;

  function draw() {
    const width = Math.max(200, canvas.parentElement.clientWidth), height = 300;
    const scale = window.devicePixelRatio || 1;
    canvas.width = width * scale; canvas.height = height * scale;
    canvas.style.height = `${height}px`;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const left = 45, right = width - 18, top = 22, bottom = height - 32;
    const max = rows.reduce((highest, row) => Math.max(highest,
      ...Object.keys(series).map(key => Number(row[key]) || 0)), 4);
    ctx.font = '11px Segoe UI, sans-serif'; ctx.fillStyle = '#667078';
    for (let i = 0; i <= 4; i++) {
      const y = bottom - (bottom - top) * i / 4;
      ctx.strokeStyle = '#dfe6e9'; ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(right, y); ctx.stroke();
      ctx.fillText(String(Math.round(max * i / 4)), 7, y + 4);
    }
    for (const [key, color] of Object.entries(series)) {
      ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.beginPath();
      rows.forEach((row, index) => {
        const x = left + (right - left) * Math.max(0, Math.min(duration, row.segundo)) / Math.max(duration, 1);
        const y = bottom - (bottom - top) * (Number(row[key]) || 0) / max;
        if (index) ctx.lineTo(x, y); else ctx.moveTo(x, y);
      });
      ctx.stroke();
    }
    ctx.fillStyle = '#667078'; ctx.fillText('0:00', left, height - 8);
    ctx.textAlign = 'right'; ctx.fillText(fmt(duration), right, height - 8); ctx.textAlign = 'left';
    const x = left + (right - left) * Math.min(position, duration) / Math.max(duration, 1);
    ctx.strokeStyle = '#182230'; ctx.lineWidth = 1; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, bottom); ctx.stroke(); ctx.setLineDash([]);
  }

  function updateMetrics() {
    let current = null;
    for (const row of rows) { if (row.segundo <= position + .01) current = row; else break; }
    for (const [id, key] of [['r-people', 'peatones_frame'], ['r-vehicles', 'vehiculos_frame'],
      ['r-medium', 'riesgo_medio_frame'], ['r-high', 'riesgo_alto_frame'],
      ['r-pcross', 'peatones_cruzaron'], ['r-vcross', 'vehiculos_cruzaron']]) {
      document.getElementById(id).textContent = current?.[key] ?? 0;
    }
    document.getElementById('review-time').textContent = `${fmt(position)} / ${fmt(duration)}`;
    seek.value = position;
    draw();
  }

  async function showFrame() {
    if (nativeMode || !frameUrl) return;
    const id = ++requestId;
    frameRequest?.abort();
    frameRequest = new AbortController();
    try {
      const time = Math.min(position, Math.max(0, duration - 1 / frameFps));
      const response = await fetch(`${frameUrl}?t=${time.toFixed(3)}&v=${id}`,
        {cache: 'no-store', signal: frameRequest.signal});
      if (!response.ok || response.status === 204) return;
      const blob = await response.blob();
      if (id !== requestId) return;
      const url = URL.createObjectURL(blob), old = image.dataset.objectUrl;
      image.src = url; image.dataset.objectUrl = url;
      if (old) URL.revokeObjectURL(old);
    } catch (error) { if (error.name !== 'AbortError') document.getElementById('review-title').textContent = error.message; }
  }

  function setPosition(value) {
    position = Math.max(0, Math.min(duration, Number(value) || 0));
    if (nativeMode) video.currentTime = position;
    else showFrame();
    updateMetrics();
  }

  function stopPlayback() {
    playing = false; clearTimeout(timer);
    if (nativeMode) video.pause();
    playButton.textContent = 'Reproducir';
  }

  function tick() {
    if (!playing || nativeMode) return;
    setPosition(Math.min(duration, position + .2));
    if (position >= duration) { stopPlayback(); return; }
    timer = setTimeout(tick, 200);
  }

  playButton.addEventListener('click', async () => {
    if (playing) { stopPlayback(); return; }
    if (position >= duration) setPosition(0);
    playing = true; playButton.textContent = 'Pausar';
    if (nativeMode) {
      try { await video.play(); }
      catch (_) { stopPlayback(); video.hidden = true; image.hidden = false; nativeMode = false; showFrame(); }
    } else tick();
  });
  document.getElementById('back-5').addEventListener('click', () => setPosition(position - 5));
  document.getElementById('forward-5').addEventListener('click', () => setPosition(position + 5));
  document.getElementById('stop-video').addEventListener('click', () => { stopPlayback(); setPosition(0); });
  seek.addEventListener('input', () => setPosition(seek.value));
  video.addEventListener('timeupdate', () => { if (nativeMode) { position = video.currentTime; updateMetrics(); } });
  video.addEventListener('loadedmetadata', () => { if (nativeMode && Number.isFinite(video.duration)) { duration = video.duration; seek.max = duration; updateMetrics(); } });
  video.addEventListener('ended', stopPlayback);
  video.addEventListener('error', () => {
    if (!nativeMode) return;
    stopPlayback(); nativeMode = false; video.hidden = true; image.hidden = false; showFrame();
  });
  canvas.addEventListener('click', event => {
    if (!duration) return;
    const rect = canvas.getBoundingClientRect();
    const left = 45, right = Math.max(left + 1, rect.width - 18);
    setPosition((event.clientX - rect.left - left) / (right - left) * duration);
  });

  fetch(`/api/reportes/sesion/${window.SAFEWALK_REVIEW_ID}`, {cache: 'no-store'})
    .then(async response => { if (!response.ok) throw Error('No se encontró este reporte.'); return response.json(); })
    .then(data => {
      rows = data.muestras.sort((a, b) => a.segundo - b.segundo);
      document.getElementById('review-title').textContent = `${data.sesion.nombre} · ${data.sesion.fuente} · ${data.sesion.inicio}`;
      document.getElementById('review-time-note').hidden = !data.tiempo_estimado;
      if (data.resumen) for (const [id, key] of [['s-people', 'max_peatones'], ['s-vehicles', 'max_vehiculos'],
        ['s-medium', 'muestras_riesgo_medio'], ['s-high', 'muestras_riesgo_alto'],
        ['s-pcross', 'peatones_cruzaron'], ['s-vcross', 'vehiculos_cruzaron'],
        ['s-alerts', 'alertas'], ['s-fps', 'fps']]) {
        document.getElementById(id).textContent = data.resumen[key] ?? 0;
      }
      if (data.video) {
        duration = data.video.duration || 0;
        frameFps = data.video.fps || 5;
        frameUrl = data.video.frame_url;
        seek.max = duration;
        showFrame();
      } else {
        stopPlayback(); controls.forEach(control => { control.disabled = true; });
        video.hidden = true; image.hidden = true;
        document.querySelector('.review-screen').textContent = 'Este reporte anterior solo conserva las métricas; no tiene video guardado.';
      }
      updateMetrics();
    }).catch(error => { document.getElementById('review-title').textContent = error.message; });
  new ResizeObserver(draw).observe(canvas.parentElement);
  window.addEventListener('pagehide', () => {
    stopPlayback(); frameRequest?.abort();
    if (image.dataset.objectUrl) URL.revokeObjectURL(image.dataset.objectUrl);
  });
})();
