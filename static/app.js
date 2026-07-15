const form = document.querySelector('#converter');
const video = document.querySelector('#video');
const dropZone = document.querySelector('#drop-zone');
const duration = document.querySelector('#duration');
const cover = document.querySelector('#cover-time');
const status = document.querySelector('#status');
const button = document.querySelector('#submit');

function showValues() {
  document.querySelector('#duration-text').textContent = `${Number(duration.value).toFixed(1)} 秒`;
  document.querySelector('#cover-text').textContent = `${Number(cover.value).toFixed(1)} 秒`;
}

function selectFile(file) {
  if (!file || !file.type.startsWith('video/')) return;
  const transfer = new DataTransfer();
  transfer.items.add(file);
  video.files = transfer.files;
  document.querySelector('#file-name').textContent = file.name;
}

document.querySelectorAll('input[name="mode"]').forEach((input) => input.addEventListener('change', () => {
  document.querySelectorAll('.choice').forEach((choice) => choice.classList.toggle('selected', choice.contains(input) && input.checked));
}));
video.addEventListener('change', () => selectFile(video.files[0]));
duration.addEventListener('input', showValues);
cover.addEventListener('input', showValues);
['dragover', 'dragenter'].forEach((name) => dropZone.addEventListener(name, (event) => { event.preventDefault(); dropZone.classList.add('dragging'); }));
['drop', 'dragleave'].forEach((name) => dropZone.addEventListener(name, (event) => { event.preventDefault(); dropZone.classList.remove('dragging'); }));
dropZone.addEventListener('drop', (event) => selectFile(event.dataTransfer.files[0]));

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!video.files[0]) return;
  button.disabled = true;
  status.textContent = '正在本机转码，请稍候…';
  try {
    const response = await fetch('/api/convert', { method: 'POST', body: new FormData(form) });
    if (!response.ok) {
      const message = await response.json().catch(() => ({ error: '转换失败。' }));
      throw new Error(message.error);
    }
    const file = await response.blob();
    const disposition = response.headers.get('Content-Disposition') || '';
    const filename = /filename="?([^";]+)"?/.exec(disposition)?.[1] || 'motion-photo-download';
    const url = URL.createObjectURL(file);
    const link = Object.assign(document.createElement('a'), { href: url, download: filename });
    link.click();
    URL.revokeObjectURL(url);
    status.textContent = '已生成并开始下载。';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
