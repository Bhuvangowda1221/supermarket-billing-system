// ── SuperMart Pro – Main JavaScript ────────────────────────────────────────

// ── Clock ──────────────────────────────────────────────────────────────────
function updateClock() {
  const el = document.getElementById('topbarClock');
  if (!el) return;
  const now = new Date();
  const time = now.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  const date = now.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  el.textContent = `${date}  ${time}`;
}
setInterval(updateClock, 1000);
updateClock();

// ── Theme Toggle ───────────────────────────────────────────────────────────
function toggleTheme() {
  const html = document.documentElement;
  const isDark = html.getAttribute('data-theme') === 'dark';
  html.setAttribute('data-theme', isDark ? 'light' : 'dark');
  document.getElementById('themeIcon').className = isDark ? 'fas fa-sun' : 'fas fa-moon';
  localStorage.setItem('theme', isDark ? 'light' : 'dark');
}

// Restore saved theme
(function () {
  const saved = localStorage.getItem('theme') || 'dark';
  document.documentElement.setAttribute('data-theme', saved);
  const icon = document.getElementById('themeIcon');
  if (icon) icon.className = saved === 'dark' ? 'fas fa-moon' : 'fas fa-sun';
})();

// ── Sidebar Toggle ─────────────────────────────────────────────────────────
const sidebar = document.getElementById('sidebar');
const mainContent = document.getElementById('mainContent');

function toggleSidebar() {
  if (!sidebar) return;
  sidebar.classList.toggle('collapsed');
  mainContent && mainContent.classList.toggle('expanded');
}

document.getElementById('sidebarToggle')?.addEventListener('click', toggleSidebar);
document.getElementById('topbarToggle')?.addEventListener('click', toggleSidebar);

// Mobile: click outside to close
document.addEventListener('click', function (e) {
  if (window.innerWidth < 768 && sidebar) {
    if (!sidebar.contains(e.target) && !document.getElementById('topbarToggle')?.contains(e.target)) {
      sidebar.classList.remove('mobile-open');
    }
  }
});

// ── Notifications ──────────────────────────────────────────────────────────
let notifOpen = false;

function loadNotifications() {
  fetch('/api/notifications')
    .then(r => r.json())
    .then(data => {
      const badge = document.getElementById('notifBadge');
      const list = document.getElementById('notifList');
      if (!badge || !list) return;

      if (data.length > 0) {
        badge.textContent = data.length;
        badge.style.display = 'flex';
      } else {
        badge.style.display = 'none';
      }

      const icons = { warning: 'fa-exclamation-triangle', info: 'fa-info-circle', success: 'fa-check-circle', danger: 'fa-times-circle' };
      list.innerHTML = data.length === 0
        ? '<div class="notif-empty"><i class="fas fa-bell-slash" style="margin-bottom:6px;display:block;font-size:1.5rem"></i>No new notifications</div>'
        : data.map(n => `
          <div class="notif-item" onclick="markRead(${n.id}, this)">
            <div class="notif-icon ${n.type}"><i class="fas ${icons[n.type] || 'fa-info-circle'}"></i></div>
            <div><div class="notif-title">${n.title}</div><div class="notif-msg">${n.message}</div></div>
          </div>`).join('');
    })
    .catch(() => {});
}

function toggleNotifications() {
  const dd = document.getElementById('notifDropdown');
  if (!dd) return;
  notifOpen = !notifOpen;
  dd.style.display = notifOpen ? 'block' : 'none';
  if (notifOpen) loadNotifications();
}

function closeNotifications() {
  const dd = document.getElementById('notifDropdown');
  if (dd) dd.style.display = 'none';
  notifOpen = false;
}

function markRead(id, el) {
  fetch(`/api/notifications/read/${id}`, { method: 'POST' })
    .then(() => { el.style.opacity = '0.4'; el.style.pointerEvents = 'none'; loadNotifications(); });
}

// Close notifications on outside click
document.addEventListener('click', function (e) {
  const dd = document.getElementById('notifDropdown');
  const btn = document.getElementById('notifBtn');
  if (dd && btn && !dd.contains(e.target) && !btn.contains(e.target)) {
    closeNotifications();
  }
});

// Poll notifications every 60 seconds
if (document.getElementById('notifBadge')) {
  loadNotifications();
  setInterval(loadNotifications, 60000);
}

// ── Auto-dismiss flash alerts ──────────────────────────────────────────────
setTimeout(() => {
  document.querySelectorAll('.alert').forEach(a => {
    a.style.transition = 'opacity 0.5s';
    a.style.opacity = '0';
    setTimeout(() => a.remove(), 500);
  });
}, 4000);

// ── Animate cards on scroll ────────────────────────────────────────────────
const observer = new IntersectionObserver((entries) => {
  entries.forEach(entry => {
    if (entry.isIntersecting) {
      entry.target.style.opacity = '1';
      entry.target.style.transform = 'translateY(0)';
    }
  });
}, { threshold: 0.1 });

document.querySelectorAll('.stat-card, .chart-card, .card-sm').forEach(card => {
  card.style.opacity = '0';
  card.style.transform = 'translateY(20px)';
  card.style.transition = 'opacity 0.5s ease, transform 0.5s ease';
  observer.observe(card);
});

// ── Number formatting helper ───────────────────────────────────────────────
window.formatINR = (n) => '₹' + parseFloat(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// ── Confirm delete helper ──────────────────────────────────────────────────
window.confirmDelete = (msg) => confirm(msg || 'Are you sure you want to delete this?');
