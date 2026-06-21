const API_BASE = 'http://127.0.0.1:8080';

const state = {
    wallpapers: [],
    currentFilter: 'all',
    selectedFilename: null,
    cachedWallpapers: {},
};

const els = {};

document.addEventListener('DOMContentLoaded', init);

let lazyLoadObserver = null;

function init() {
    cacheEls();
    bindEvents();
    initLazyLoad();
    loadAll();
}

function initLazyLoad() {
    if ('IntersectionObserver' in window) {
        lazyLoadObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    const img = entry.target;
                    const src = img.dataset.src;
                    if (src) {
                        img.src = src;
                        img.removeAttribute('data-src');
                    }
                    lazyLoadObserver.unobserve(img);
                }
            });
        }, {
            rootMargin: '50px',
            threshold: 0.1
        });
    }
}

function cacheEls() {
    els.grid = document.getElementById('galleryGrid');
    els.previewDetail = document.getElementById('previewDetail');
    els.previewPlaceholder = document.getElementById('previewPlaceholder');
    els.previewImg = document.getElementById('previewImg');
    els.previewName = document.getElementById('previewName');
    els.previewMeta = document.getElementById('previewMeta');
    els.btnDownload = document.getElementById('btnDownload');
    els.btnSet = document.getElementById('btnSetWallpaper');
    els.btnFavorite = document.getElementById('btnFavorite');
    els.favText = document.getElementById('favText');
    els.btnDelete = document.getElementById('btnDelete');
    els.btnRotate = document.getElementById('btnRotate');
    els.autoRotateControl = document.getElementById('autoRotateControl');
    els.intervalSelect = document.getElementById('intervalSelect');
    els.btnAutoRotate = document.getElementById('btnAutoRotate');
    els.chkAutoDownload = document.getElementById('chkAutoDownload');
    els.toast = document.getElementById('toast');
    els.toastText = document.getElementById('toastText');
    els.apiStatus = document.getElementById('apiStatus');
    els.storageTotal = document.getElementById('storageTotal');
    els.storageFav = document.getElementById('storageFav');
    els.statBing = document.getElementById('statBing');
    els.statUnsplash = document.getElementById('statUnsplash');
}

function bindEvents() {
    document.querySelectorAll('.filter-tab').forEach(tab => {
        tab.addEventListener('click', () => {
            document.querySelectorAll('.filter-tab').forEach(t => t.classList.remove('active'));
            tab.classList.add('active');
            state.currentFilter = tab.dataset.filter;
            loadWallpapers();
        });
    });

    els.btnDownload.addEventListener('click', downloadWallpapers);
    els.btnSet.addEventListener('click', setAsWallpaper);
    els.btnFavorite.addEventListener('click', toggleFavoriteDetail);
    els.btnDelete.addEventListener('click', deleteWallpaper);
    els.btnRotate.addEventListener('click', rotateWallpaper);
    els.btnAutoRotate.addEventListener('click', toggleAutoRotate);
    els.intervalSelect.addEventListener('change', changeAutoInterval);
}

async function loadAll() {
    // 首次加载时自动重试连接
    for (let retry = 0; retry < 3; retry++) {
        try {
            const [wallpapers, stats, autoStatus] = await Promise.all([
                apiGet('/api/meta'),
                apiGet('/api/stats').catch(() => null),
                apiGet('/api/auto-rotate/status').catch(() => null),
            ]);

            state.wallpapers = Array.isArray(wallpapers) ? wallpapers : [];
            setApiStatus(true);
            renderStats(stats);
            renderAutoRotateStatus(autoStatus);
            loadWallpapers();

            if (state.selectedFilename) {
                selectWallpaper(state.selectedFilename);
            }
            return; // 成功则退出
        } catch (err) {
            if (retry < 2) {
                await new Promise(r => setTimeout(r, 1500)); // 等1.5秒重试
            } else {
                setApiStatus(false);
                showToast('无法连接后端服务 (127.0.0.1:8080)', 'error');
                renderGallery([]);
        }
    }
}
}

async function loadWallpapers() {
    const cacheKey = state.currentFilter;
    if (state.cachedWallpapers[cacheKey]) {
        state.wallpapers = state.cachedWallpapers[cacheKey];
        renderGallery(state.wallpapers);
        renderStats(null);
        return;
    }

    let endpoint = '/api/meta';
    if (state.currentFilter === 'today') endpoint = '/api/today';
    else if (state.currentFilter === 'favorites') endpoint = '/api/favorites';

    try {
        const data = await apiGet(endpoint);
        const list = Array.isArray(data) ? data : [];
        state.wallpapers = list;
        state.cachedWallpapers[cacheKey] = list;
        renderGallery(list);
        renderStats(null);
    } catch (err) {
        showToast('加载壁纸失败', 'error');
    }
}

function renderGallery(list) {
    els.grid.innerHTML = '';

    if (!list || list.length === 0) {
        els.grid.innerHTML = `
            <div style="grid-column:1/-1;padding:60px 20px;text-align:center;color:var(--text-muted);display:flex;flex-direction:column;align-items:center;gap:16px;border:1px dashed var(--border);border-radius:16px;">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" style="width:48px;height:48px;opacity:0.5">
                    <rect x="3" y="3" width="18" height="18" rx="2"/>
                    <circle cx="8.5" cy="8.5" r="1.5" fill="currentColor"/>
                    <polyline points="21 15 16 10 5 21"/>
                </svg>
                <p>暂无壁纸，点击右上角下载新壁纸</p>
            </div>`;
        els.previewPlaceholder.style.display = 'flex';
        els.previewDetail.style.display = 'none';
        return;
    }

    list.forEach(item => {
        const card = document.createElement('div');
        card.className = 'wallpaper-card' + (item.filename === state.selectedFilename ? ' selected' : '');
        card.dataset.filename = item.filename;

        const src = item.source || 'other';
        const srcText = src === 'bing' ? 'Bing' : (src === 'unsplash' ? 'Unsplash' : src);

        card.innerHTML = `
            <div class="card-image">
                <img data-src="${API_BASE}/wallpapers/${encodeURIComponent(item.filename)}"
                     src="data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 400 300%22><rect fill=%22%231e1e2e%22 width=%22400%22 height=%22300%22/></svg>"
                     alt="${item.filename}"
                     onerror="this.onerror=null;this.src='data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 400 300%22><rect fill=%22%231e1e2e%22 width=%22400%22 height=%22300%22/><text x=%22200%22 y=%22150%22 text-anchor=%22middle%22 fill=%22%236b7280%22 font-size=%2218%22>图片加载失败</text></svg>'">
                <div class="source-badge ${src}">${srcText}</div>
                <button class="favorite-btn ${item.favorite ? 'active' : ''}" data-filename="${item.filename}">
                    <svg viewBox="0 0 24 24" fill="${item.favorite ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2">
                        <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>
                    </svg>
                </button>
            </div>
            <div class="card-info">
                <span class="card-name">${item.filename}</span>
                <span class="card-meta">${item.resolution || ''} · ${item.date || ''}</span>
            </div>
        `;

        card.addEventListener('click', (e) => {
            if (e.target.closest('.favorite-btn')) return;
            selectWallpaper(item.filename);
        });

        const favBtn = card.querySelector('.favorite-btn');
        favBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            toggleFavorite(item.filename);
        });

        els.grid.appendChild(card);
        
        const img = card.querySelector('img[data-src]');
        if (img && lazyLoadObserver) {
            lazyLoadObserver.observe(img);
        }
    });
}

function renderStats(stats) {
    if (!stats) {
        stats = { total: state.wallpapers.length, favorites: 0, by_source: {} };
        state.wallpapers.forEach(w => {
            const src = w.source || 'unknown';
            stats.by_source[src] = (stats.by_source[src] || 0) + 1;
            if (w.favorite) stats.favorites++;
        });
    }

    const total = stats.total || 0;
    const favCount = stats.favorites || 0;
    const bingCount = stats.by_source?.bing || 0;
    const unsplashCount = stats.by_source?.unsplash || 0;

    els.storageTotal.textContent = `${total}`;
    els.storageFav.textContent = `${favCount}`;
    els.statBing.textContent = bingCount;
    els.statUnsplash.textContent = unsplashCount;
}

function selectWallpaper(filename) {
    const item = state.wallpapers.find(w => w.filename === filename);
    if (!item) return;

    state.selectedFilename = filename;
    els.previewPlaceholder.style.display = 'none';
    els.previewDetail.style.display = 'flex';
    
    els.previewImg.src = `${API_BASE}/wallpapers/${encodeURIComponent(filename)}`;
    els.previewImg.alt = filename;
    els.previewName.textContent = filename;

    const src = item.source || '未知';
    const res = item.resolution || '未知';
    const date = item.date || '';
    els.previewMeta.textContent = `${res} · ${src} · ${date}`;

    if (item.favorite) {
        els.btnFavorite.classList.add('active');
        els.favText.textContent = '取消收藏';
        els.btnFavorite.querySelector('svg').setAttribute('fill', 'currentColor');
    } else {
        els.btnFavorite.classList.remove('active');
        els.favText.textContent = '收藏';
        els.btnFavorite.querySelector('svg').setAttribute('fill', 'none');
    }

    document.querySelectorAll('.wallpaper-card').forEach(c => {
        c.classList.toggle('selected', c.dataset.filename === filename);
    });
}

async function toggleFavorite(filename) {
    try {
        const result = await apiPost('/api/favorites', { filename });
        if (result.ok) {
            const item = state.wallpapers.find(w => w.filename === filename);
            if (item) item.favorite = result.favorite;
            
            if (filename === state.selectedFilename) {
                els.btnFavorite.classList.toggle('active', result.favorite);
                els.favText.textContent = result.favorite ? '取消收藏' : '收藏';
                els.btnFavorite.querySelector('svg').setAttribute('fill', result.favorite ? 'currentColor' : 'none');
            }
            
            const card = document.querySelector(`.wallpaper-card[data-filename="${filename}"]`);
            if (card) {
                const favBtn = card.querySelector('.favorite-btn');
                favBtn.classList.toggle('active', result.favorite);
                favBtn.querySelector('svg').setAttribute('fill', result.favorite ? 'currentColor' : 'none');
            }
            
            renderStats(null);
        }
    } catch (err) {
        showToast('操作失败', 'error');
    }
}

async function loadStatsOnly() {
    try {
        const stats = await apiGet('/api/stats');
        renderStats(stats);
    } catch {}
}

function toggleFavoriteDetail() {
    if (!state.selectedFilename) return;
    toggleFavorite(state.selectedFilename);
}

async function setAsWallpaper() {
    if (!state.selectedFilename) {
        showToast('请先选择一张壁纸', 'error');
        return;
    }
    els.btnSet.disabled = true;
    try {
        const result = await apiPost('/api/set-wallpaper', { filename: state.selectedFilename });
        showToast(result.ok ? '✓ 已成功设置为桌面壁纸' : '设置失败：' + (result.error || ''), result.ok ? 'success' : 'error');
    } catch (err) {
        showToast('设置失败，请检查后端', 'error');
    }
    els.btnSet.disabled = false;
}

async function rotateWallpaper() {
    els.btnRotate.disabled = true;
    try {
        const result = await apiPost('/api/rotate', {});
        if (result.ok) {
            showToast('✓ 已切换到新壁纸', 'success');
            await loadAll();
        } else {
            showToast('随机切换失败：' + (result.error || ''), 'error');
        }
    } catch (err) {
        showToast('随机切换失败', 'error');
    }
    els.btnRotate.disabled = false;
}

async function toggleAutoRotate() {
    const btn = els.btnAutoRotate;
    const isRunning = btn.classList.contains('running');

    if (isRunning) {
        // 停止
        btn.disabled = true;
        try {
            const result = await apiPost('/api/auto-rotate/stop', {});
            if (result.ok) {
                renderAutoRotateStatus({ running: false, interval: 0 });
                showToast('✓ 定时换壁纸已停止', 'success');
            }
        } catch (err) {
            showToast('停止失败', 'error');
        }
        btn.disabled = false;
    } else {
        // 启动
        const interval = parseInt(els.intervalSelect.value) || 5;
        const download = els.chkAutoDownload.checked;
        btn.disabled = true;
        try {
            const result = await apiPost('/api/auto-rotate/start', { interval, download });
            if (result.ok) {
                renderAutoRotateStatus({ running: true, interval, download });
                const dlText = download ? '，自动下载已开启' : '';
                showToast(`✓ 已启动，每 ${interval} 分钟自动换壁纸${dlText}`, 'success');
            }
        } catch (err) {
            showToast('启动失败', 'error');
        }
        btn.disabled = false;
    }
}

function renderAutoRotateStatus(status) {
    if (!status) return;
    const btn = els.btnAutoRotate;
    const select = els.intervalSelect;
    const chk = els.chkAutoDownload;

    if (status.running) {
        btn.classList.add('running');
        btn.querySelector('span').textContent = `每${status.interval}分钟`;
        select.value = String(status.interval);
        if (status.download) {
            chk.checked = true;
        }
    } else {
        btn.classList.remove('running');
        btn.querySelector('span').textContent = '定时换';
    }
}

async function changeAutoInterval() {
    // 只在正在运行时才同步更新后台
    if (!els.btnAutoRotate.classList.contains('running')) return;
    const interval = parseInt(els.intervalSelect.value) || 5;
    const download = els.chkAutoDownload.checked;
    try {
        await apiPost('/api/auto-rotate/stop', {});
        const result = await apiPost('/api/auto-rotate/start', { interval, download });
        if (result.ok) {
            renderAutoRotateStatus({ running: true, interval, download });
            showToast(`✓ 间隔已更新为 ${interval} 分钟`, 'success');
        }
    } catch (err) {
        showToast('更新间隔失败', 'error');
    }
}

async function deleteWallpaper() {
    if (!state.selectedFilename) {
        showToast('请先选择一张壁纸', 'error');
        return;
    }
    if (!confirm(`确定要删除 "${state.selectedFilename}" 吗？`)) return;

    try {
        await apiDelete('/api/wallpapers/' + encodeURIComponent(state.selectedFilename));
        state.selectedFilename = null;
        els.previewPlaceholder.style.display = 'flex';
        els.previewDetail.style.display = 'none';
        showToast('已删除', 'success');
        state.cachedWallpapers = {};
        await loadAll();
    } catch (err) {
        showToast('删除失败', 'error');
    }
}

async function downloadWallpapers() {
    els.btnDownload.disabled = true;
    els.btnDownload.querySelector('span').textContent = '下载中...';

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 120000);

    try {
        const result = await apiPost('/api/download', {}, controller.signal);
        clearTimeout(timeoutId);
        const ok = result.results ? result.results.filter(r => r.ok).length : 0;
        const total = result.results ? result.results.length : 0;
        showToast(`下载完成：${ok}/${total} 成功`, 'success');
        state.cachedWallpapers = {};
        await loadAll();
    } catch (err) {
        clearTimeout(timeoutId);
        showToast('下载超时或失败，请确认网络正常', 'error');
    }

    els.btnDownload.querySelector('span').textContent = '下载新壁纸';
    els.btnDownload.disabled = false;
}

function showToast(message, type = 'info') {
    els.toast.className = 'toast' + (type === 'success' ? ' success' : type === 'error' ? ' error' : '');
    els.toast.style.display = 'block';
    els.toastText.textContent = message;
    clearTimeout(els.toast._timer);
    els.toast._timer = setTimeout(() => { els.toast.style.display = 'none'; }, 3500);
}

function setApiStatus(connected) {
    els.apiStatus.className = 'api-status' + (connected ? ' connected' : ' disconnected');
}

async function apiGet(path) {
    const start = performance.now();
    try {
        const res = await fetch(API_BASE + path);
        const end = performance.now();
        console.log(`API GET ${path}: ${(end - start).toFixed(2)}ms`);
        return res.json();
    } catch (err) {
        const end = performance.now();
        console.log(`API GET ${path} FAILED: ${(end - start).toFixed(2)}ms`);
        throw err;
    }
}

async function apiPost(path, body, signal) {
    const start = performance.now();
    try {
        const res = await fetch(API_BASE + path, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
            signal,
        });
        const end = performance.now();
        console.log(`API POST ${path}: ${(end - start).toFixed(2)}ms`);
        return res.json();
    } catch (err) {
        const end = performance.now();
        console.log(`API POST ${path} FAILED: ${(end - start).toFixed(2)}ms`);
        throw err;
    }
}

async function apiDelete(path) {
    const start = performance.now();
    try {
        const res = await fetch(API_BASE + path, { method: 'DELETE' });
        const end = performance.now();
        console.log(`API DELETE ${path}: ${(end - start).toFixed(2)}ms`);
        return res.json();
    } catch (err) {
        const end = performance.now();
        console.log(`API DELETE ${path} FAILED: ${(end - start).toFixed(2)}ms`);
        throw err;
    }
}