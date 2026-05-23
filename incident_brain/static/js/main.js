/* ── Incident Brain · main.js ──────────────────────────────────────────────── */

// ── Live clock ─────────────────────────────────────────────────────────────────
(function initClock() {
  const el = document.getElementById('live-clock');
  if (!el) return;
  function tick() {
    const now = new Date();
    el.textContent = now.toUTCString().replace(' GMT', ' UTC');
  }
  tick();
  setInterval(tick, 1000);
})();


// ── Toast notification ─────────────────────────────────────────────────────────
function showToast(message, type = 'info') {
  // Remove existing toast
  const existing = document.getElementById('toast');
  if (existing) existing.remove();

  const icons = {
    info:    'fas fa-info-circle',
    success: 'fas fa-check-circle',
    error:   'fas fa-exclamation-circle',
    warning: 'fas fa-exclamation-triangle',
  };
  const colors = {
    info:    '#60a5fa',
    success: '#34d399',
    error:   '#f87171',
    warning: '#fbbf24',
  };

  const toast = document.createElement('div');
  toast.id = 'toast';
  toast.innerHTML = `
    <i class="${icons[type] || icons.info}" style="color:${colors[type] || colors.info};"></i>
    <span>${message}</span>
  `;
  document.body.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(20px)';
    toast.style.transition = 'opacity 0.3s, transform 0.3s';
    setTimeout(() => toast.remove(), 300);
  }, 3000);
}


// ── Feed filter buttons ────────────────────────────────────────────────────────
function initFeedFilters() {
  const buttons = document.querySelectorAll('.filter-btn');
  const cards   = document.querySelectorAll('.incident-card');
  if (!buttons.length) return;

  buttons.forEach(btn => {
    btn.addEventListener('click', () => {
      // Update active state
      buttons.forEach(b => b.classList.remove('active-filter'));
      btn.classList.add('active-filter');

      const filter = btn.dataset.filter;

      cards.forEach(card => {
        if (filter === 'all' || card.dataset.severity === filter) {
          card.style.display = '';
          card.style.animation = 'fade-in 0.25s ease-out';
        } else {
          card.style.display = 'none';
        }
      });
    });
  });
}


// ── Live countdown + simulated new incident injection ─────────────────────────
function initLiveCountdown() {
  const countdownEl = document.getElementById('countdown-val');
  const refreshIcon = document.getElementById('refresh-icon');
  const feedEl      = document.getElementById('incident-feed');
  if (!countdownEl || !feedEl) return;

  let seconds = 30;
  let injected = false;

  const interval = setInterval(() => {
    seconds--;
    countdownEl.textContent = seconds;

    if (seconds <= 0) {
      seconds = 30;

      // Spin the refresh icon
      if (refreshIcon) {
        refreshIcon.style.transition = 'transform 0.5s';
        refreshIcon.style.transform = 'rotate(360deg)';
        setTimeout(() => {
          refreshIcon.style.transition = '';
          refreshIcon.style.transform = '';
        }, 600);
      }

      // Inject a simulated new INFO alert once
      if (!injected) {
        injected = true;
        injectLiveAlert();
      }
    }
  }, 1000);
}

function injectLiveAlert() {
  const target = document.getElementById('live-inject-target');
  if (!target) return;

  const now = new Date();
  const timeStr = 'just now';

  const card = document.createElement('div');
  card.className = 'incident-card new-incident-card rounded-xl overflow-hidden';
  card.dataset.severity = 'info';
  card.style.cssText = 'background-color:#111827; border:1px solid #3b82f640;';

  card.innerHTML = `
    <div class="flex items-stretch">
      <div class="w-1 flex-shrink-0 bg-blue-500"></div>
      <div class="flex-1 px-5 py-4">
        <div class="flex items-start justify-between gap-4">
          <div class="flex-1 min-w-0">
            <div class="flex items-center gap-3 mb-1.5 flex-wrap">
              <span class="text-xs font-mono font-semibold" style="color:#6366f1;">INC-LIVE</span>
              <span class="text-xs font-semibold px-2 py-0.5 rounded-full badge-info">INFO</span>
              <span class="text-xs font-medium px-2 py-0.5 rounded-full badge-warning">
                <span class="w-1.5 h-1.5 rounded-full bg-amber-400 inline-block mr-1 pulse-dot"></span>
                Active
              </span>
              <span class="text-xs px-2 py-0.5 rounded-full"
                    style="background-color:#3b82f620; color:#60a5fa; border:1px solid #3b82f640;">
                🔴 LIVE
              </span>
            </div>
            <h3 class="text-base font-semibold mb-1" style="color:#f9fafb;">
              Elevated Error Rate Detected — notification-service
            </h3>
            <div class="flex items-center gap-4 text-xs" style="color:#9ca3af;">
              <span><i class="fas fa-server mr-1"></i>notification-service</span>
              <span><i class="fas fa-clock mr-1"></i>${timeStr}</span>
            </div>
          </div>
          <div class="flex items-center gap-2 flex-shrink-0">
            <div class="flex items-center gap-1 text-xs px-2 py-1 rounded"
                 style="background-color:#3b82f615; color:#60a5fa;">
              <i class="fas fa-satellite-dish text-xs"></i>
              <span>Live alert</span>
            </div>
            <a href="#"
               class="text-sm font-semibold px-4 py-2 rounded-lg"
               style="background-color:#6366f1; color:white;">
              Analyze →
            </a>
          </div>
        </div>
      </div>
    </div>
  `;

  // Insert before the target (at the top of the feed)
  const feed = document.getElementById('incident-feed');
  feed.insertBefore(card, feed.firstChild);

  showToast('New alert received: notification-service', 'warning');
}


// ── Confidence bar animation ───────────────────────────────────────────────────
(function animateConfidenceBars() {
  document.querySelectorAll('.confidence-bar').forEach(bar => {
    const targetWidth = bar.style.width;
    bar.style.width = '0%';
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        bar.style.transition = 'width 1s ease-out';
        bar.style.width = targetWidth;
      });
    });
  });
})();


// ── Postmortem renderer ────────────────────────────────────────────────────────
(function renderPostmortem() {
  const container = document.getElementById('postmortem-content');
  if (!container) return;

  const raw = document.getElementById('raw-postmortem');
  if (!raw) return;

  const md = raw.value;
  container.innerHTML = parseMarkdown(md);
})();

function parseMarkdown(text) {
  if (!text) return '';

  let html = text
    // Escape HTML entities first
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

  // Code blocks (``` ... ```)
  html = html.replace(/```(\w*)\n([\s\S]*?)```/g, (_, lang, code) => {
    return `<pre><code class="lang-${lang}">${code.trim()}</code></pre>`;
  });

  // Inline code
  html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

  // H1
  html = html.replace(/^# (.+)$/gm, '<h1 class="pm-h1">$1</h1>');
  // H2
  html = html.replace(/^## (.+)$/gm, '<h2 class="pm-h2">$1</h2>');
  // H3
  html = html.replace(/^### (.+)$/gm, '<h3 class="pm-h3">$1</h3>');

  // Bold
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  // Italic
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');

  // Horizontal rule
  html = html.replace(/^---$/gm, '<hr>');

  // Tables
  html = html.replace(/((?:\|.+\|\n)+)/g, (tableBlock) => {
    const rows = tableBlock.trim().split('\n');
    if (rows.length < 2) return tableBlock;

    let tableHtml = '<table>';
    rows.forEach((row, i) => {
      if (row.match(/^\|[-| :]+\|$/)) return; // separator row
      const cells = row.split('|').filter((_, idx, arr) => idx > 0 && idx < arr.length - 1);
      if (i === 0) {
        tableHtml += '<thead><tr>' + cells.map(c => `<th>${c.trim()}</th>`).join('') + '</tr></thead><tbody>';
      } else if (!row.match(/^\|[-| :]+\|$/)) {
        tableHtml += '<tr>' + cells.map(c => `<td>${c.trim()}</td>`).join('') + '</tr>';
      }
    });
    tableHtml += '</tbody></table>';
    return tableHtml;
  });

  // Unordered lists
  html = html.replace(/((?:^- .+\n?)+)/gm, (block) => {
    const items = block.trim().split('\n').map(l => `<li>${l.replace(/^- /, '')}</li>`).join('');
    return `<ul>${items}</ul>`;
  });

  // Ordered lists
  html = html.replace(/((?:^\d+\. .+\n?)+)/gm, (block) => {
    const items = block.trim().split('\n').map(l => `<li>${l.replace(/^\d+\. /, '')}</li>`).join('');
    return `<ol>${items}</ol>`;
  });

  // Paragraphs — wrap lines that aren't already wrapped in a block element
  html = html.replace(/^(?!<[huptol]|<pre|<hr|<table|<thead|<tbody|<tr)(.+)$/gm, (line) => {
    if (line.trim() === '') return '';
    return `<p>${line}</p>`;
  });

  // Clean up extra blank lines
  html = html.replace(/\n{3,}/g, '\n\n');

  return html;
}
