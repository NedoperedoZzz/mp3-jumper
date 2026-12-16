const mergeBtn = document.getElementById('mergeBtn');
const addBtn = document.getElementById('addBtn');
const fileInput = document.getElementById('fileInput');
const badge = document.getElementById('backendStatus');
const generateBtn = document.getElementById('generateTitleBtn');
const titleInfo = document.getElementById('titleInfo');
const smartModeInput = document.getElementById('smartMode');
smartModeInput.addEventListener('change', () => {
    document.getElementById('modeHint').hidden = smartModeInput.checked;
});
let backendOnline = false;
let busy = false;

function updateControls() {
    mergeBtn.disabled = busy || !backendOnline || selectedFiles.length < 2;
    addBtn.disabled = busy;
    document.getElementById('fileList').inert = busy;
    document.getElementById('smartMode').disabled = busy;
}

async function checkBackend() {
    badge.textContent = 'Проверяем связь с сервером…';
    try {
        const res = await fetch('/api/health', {cache: 'no-store'});
        if (!res.ok) throw new Error();
        const info = await res.json();
        backendOnline = !!info.ffmpeg;
        generateBtn.hidden = !info.llm?.configured;
        titleInfo.hidden = generateBtn.hidden;
        const model = info.llm?.model || 'ИИ';
        titleInfo.textContent = `По нажатию кнопки ${model} получит исполнителей и названия первых 20 треков. Если названия нет, используем имя файла. Аудио модели не отправляется.`;
        document.getElementById('smartOption').hidden = !info.smart;
        badge.className = 'backend-status backend-status--' + (backendOnline ? 'ok' : 'warn');
        badge.textContent = backendOnline
            ? 'Сервер на связи. Формат готового микса — MP3.'
            : 'На сервере недоступен FFmpeg. Нажмите здесь, чтобы повторить проверку.';
    } catch {
        backendOnline = false;
        generateBtn.hidden = titleInfo.hidden = true;
        badge.className = 'backend-status backend-status--off';
        badge.textContent = 'Сервер не отвечает. Нажмите здесь, чтобы повторить проверку.';
    }
    updateControls();
}

async function errorFromResponse(res) {
    try {
        const body = await res.json();
        if (body && (body.error || body.detail)) {
            return typeof body.detail === 'string' ? body.detail : body.error;
        }
    } catch (e) { /* тело не JSON (например, 404 от GitHub Pages) */ }
    return `ошибка сервера (${res.status})`;
}

let currentSessionId = null;
let selectedFiles = [];

// 1. Загрузка файлов
addBtn.addEventListener('click', () => fileInput.click());
fileInput.addEventListener('change', (e) => {
    const newFiles = Array.from(e.target.files);
    selectedFiles = selectedFiles.concat(newFiles);
    e.target.value = '';
    renderFileList();
});

// 2. Отрисовка списка с Drag-and-Drop
function renderFileList() {
    const list = document.getElementById('fileList');
    list.innerHTML = '';
    selectedFiles.forEach((file, index) => {
        const li = document.createElement('li');
        li.draggable = true;
        li.dataset.index = index;
        li.innerHTML = `
            <span class="drag-icon">≡</span>
            <span class="track-title"><b>${index + 1}.</b> </span>
            <span class="delete-btn" title="Удалить трек" onclick="removeFile(event, ${index})">🗑️</span>
        `;
        li.querySelector('.track-title').append(file.name);
        li.addEventListener('dragstart', handleDragStart);
        li.addEventListener('dragover', handleDragOver);
        li.addEventListener('drop', handleDrop);
        li.addEventListener('dragend', handleDragEnd);
        list.appendChild(li);
    });
    updateControls();
}

function removeFile(event, index) {
    event.stopPropagation();
    selectedFiles.splice(index, 1);
    renderFileList();
    if (selectedFiles.length === 0) {
        document.getElementById('fileInput').value = '';
    }
}

let dragSrcEl = null;
function handleDragStart(e) {
    dragSrcEl = this;
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/html', this.innerHTML);
    this.classList.add('dragging');
}
function handleDragOver(e) {
    if (e.preventDefault) e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    return false;
}
function handleDrop(e) {
    if (e.stopPropagation) e.stopPropagation();
    if (dragSrcEl && dragSrcEl !== this) {
        const oldIndex = parseInt(dragSrcEl.dataset.index);
        const newIndex = parseInt(this.dataset.index);
        const movedItem = selectedFiles.splice(oldIndex, 1)[0];
        selectedFiles.splice(newIndex, 0, movedItem);
        renderFileList();
    }
    return false;
}
function handleDragEnd(e) {
    dragSrcEl = null;
    this.classList.remove('dragging');
}

// 3. Отправка на сервер
document.getElementById('mergeBtn').addEventListener('click', async () => {
    const btn = document.getElementById('mergeBtn');
    const progress = document.getElementById('progressContainer');
    const smartMode = document.getElementById('smartMode').checked;
    const formData = new FormData();

    selectedFiles.forEach(file => formData.append('files', file));
    formData.append('use_smart', smartMode ? 'true' : 'false');

    busy = true;
    updateControls();
    btn.style.display = 'none';
    progress.style.display = 'block';

    try {
        const res = await fetch('/api/merge', { method: 'POST', body: formData });
        if (!res.ok) throw new Error(await errorFromResponse(res));
        const data = await res.json();
        currentSessionId = data.session_id;
        progress.style.display = 'none';

        document.getElementById('resultSection').style.display = 'block';
        document.getElementById('audioPlayer').src = `/api/download/${currentSessionId}`;

        addBtn.hidden = true;
        document.getElementById('fileList').hidden = true;
        const tsRes = await fetch(`/api/timestamps/${currentSessionId}`);
        if (tsRes.ok) {
            const tsData = await tsRes.json();
            const tsDiv = document.getElementById('timestamps');
            const tsList = document.getElementById('tsList');
            tsList.innerHTML = '';
            tsData.forEach((ts, i) => {
                const formatTime = (sec) => {
                    const m = Math.floor(sec / 60);
                    const s = Math.floor(sec % 60);
                    return `${m}:${s < 10 ? '0' : ''}${s}`;
                };
                const row = document.createElement('li');
                row.textContent = `${formatTime(ts.start)} – ${formatTime(ts.end)} · ${i+1}. ${ts.track}`;
                tsList.appendChild(row);
                if (smartMode && ts.overlap) {
                    const join = document.createElement('div');
                    join.className = 'join';
                    join.textContent = `↳ Переход ${ts.overlap.toLocaleString('ru-RU')} с` +
                        (ts.aligned ? ' · по ритму' : ' · плавный');
                    row.appendChild(join);
                }
            });
            tsDiv.style.display = 'block';
        }
    } catch (err) {
        if (currentSessionId) return; // Микс доступен даже без тайм-кодов.
        busy = false;
        updateControls();
        alert(`Не получилось склеить. ${err.message}`);
        progress.style.display = 'none';
        btn.style.display = 'block';
    }
});

// ИИ-название
document.getElementById('generateTitleBtn').addEventListener('click', async () => {
    const btn = document.getElementById('generateTitleBtn');
    if (!currentSessionId) {
        alert("Сначала склейте треки: сервер предлагает название по метаданным готового микса.");
        return;
    }
    const formData = new FormData();
    formData.append('session_id', currentSessionId);
    const session = currentSessionId;
    btn.disabled = true;
    btn.textContent = "Подбираем название…";
    try {
        const res = await fetch('/api/generate-title', { method: 'POST', body: formData });
        if (!res.ok) throw new Error(await errorFromResponse(res));
        const data = await res.json();
        if (session === currentSessionId) document.getElementById('mixTitle').value = data.title;
    } catch (err) {
        if (session === currentSessionId) alert(`Не удалось придумать название. ${err.message}`);
    } finally {
        btn.disabled = false;
        btn.textContent = "✨ Придумать ещё";
    }
});

// Скачивание
document.getElementById('downloadBtn').addEventListener('click', () => {
    let title = document.getElementById('mixTitle').value.trim();
    if (!title) title = "my_mix";
    if (!title.toLowerCase().endsWith("(mix)")) title += " (Mix)";
    window.location.href = `/api/download/${currentSessionId}?filename=${encodeURIComponent(title)}.mp3`;
});

// Сброс
document.getElementById('resetBtn').addEventListener('click', () => {
    busy = false;
    addBtn.hidden = false;
    document.getElementById('fileList').hidden = false;
    selectedFiles = [];
    currentSessionId = null;
    generateBtn.textContent = "✨ Придумать название";
    document.getElementById('fileInput').value = '';
    renderFileList();
    const audio = document.getElementById('audioPlayer');
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    document.getElementById('resultSection').style.display = 'none';
    document.getElementById('timestamps').style.display = 'none';
    document.getElementById('mixTitle').value = 'my_mix';
    document.getElementById('mergeBtn').style.display = 'block';
    document.getElementById('mergeBtn').disabled = true;
});

// Проверка бэкенда при загрузке и по клику на плашку
checkBackend();
document.getElementById('backendStatus')?.addEventListener('click', checkBackend);
