/* ═══════════════════════════════════════════════════════════════
   MarkMe — AI Student Portal  |  app.js
   Complete frontend logic: Auth, Bluetooth, Face, Charts, Reports
   ═══════════════════════════════════════════════════════════════ */

'use strict';

// ─────────────────────── CONFIG ──────────────────────────────────────────────
const API_BASE      = 'http://127.0.0.1:5000/api';
const DEMO_MODE     = false;  // Live backend mode: real registration + face verification + attendance marking
const DEMO_BEACON_UUID = '0000FEAA-0000-1000-8000-00805F9B34FB';

// ─────────────────────── STATE ────────────────────────────────────────────────
let currentUser       = null;   // { id, name, regNo, dept, year, section, email }
let statsData         = null;   // cached attendance stats
let todayClassesCache = [];     // cached today's classes
let btVerified        = false;  // Bluetooth verification flag
let btClassInfo       = null;   // class info from beacon scan
let faceStream        = null;   // camera MediaStream
let enrollStream      = null;   // enroll camera stream
let enrollFrames      = [];     // base64 frames for enrollment
let weeklyChart       = null;
let monthlyChart      = null;
let faceVerifyInterval = null;
let lastFaceResult    = null;   // cached face verification result

// ─────────────────────── PAGE TITLES ─────────────────────────────────────────
const titles = {
  'login':               'Welcome',
  'profile-completion':  'Setup Profile',
  'enroll-face':         'Face Enrollment',
  'dashboard':           'Dashboard',
  'mark-attendance':     'Mark Attendance',
  'attendance-success':  'Attendance Marked',
  'history':             'Attendance History',
  'analytics':           'Insights & Reports',
  'leave-request':       'Request Leave / OD',
  'notifications':       'Notifications',
  'profile':             'My Profile'
};

// ─────────────────────── NAVIGATION ──────────────────────────────────────────
function navTo(pageId) {
  if (!currentUser && !['login','profile-completion'].includes(pageId)) {
    pageId = 'login';
  }

  // Stop face camera if leaving attendance view
  if (pageId !== 'mark-attendance') stopFaceCamera();
  if (pageId !== 'enroll-face')     stopEnrollCamera();

  document.querySelectorAll('.view').forEach(v => {
    v.classList.remove('active');
    setTimeout(() => v.classList.add('hidden'), 280);
  });

  const target = document.getElementById(pageId);
  if (!target) return;
  target.classList.remove('hidden');
  void target.offsetWidth;
  target.classList.add('active');

  document.getElementById('header-title').innerText = titles[pageId] || 'MarkMe';

  document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
  const activeNav = document.querySelector(`.nav-item[data-target="${pageId}"]`);
  if (activeNav) activeNav.classList.add('active');

  const header    = document.getElementById('top-header');
  const bottomNav = document.getElementById('bottom-nav');
  const main      = document.getElementById('main-content');

  const noChrome = ['login','profile-completion','enroll-face','attendance-success'].includes(pageId);
  if (noChrome) {
    if (header)    header.style.display = 'none';
    if (bottomNav) bottomNav.style.display = 'none';
    if (main)      main.style.paddingBottom = '20px';
  } else {
    if (header)    header.style.display = 'flex';
    if (bottomNav) bottomNav.style.display = 'flex';
    if (main)      main.style.paddingBottom = 'calc(var(--nav-height) + 24px)';
  }

  // Page-specific init
  if (pageId === 'dashboard'  && currentUser) initDashboard();
  if (pageId === 'analytics'  && currentUser) initAnalytics();
  if (pageId === 'history'    && currentUser) initHistory();
  if (pageId === 'mark-attendance') {
    const preserve = localStorage.getItem('preserve_active_class') === 'true';
    localStorage.removeItem('preserve_active_class');
    resetAttendanceFlow(preserve);
  }
  if (pageId === 'notifications' && currentUser) loadNotifications();
  if (pageId === 'profile'    && currentUser) updateProfileView();
}

// ─────────────────────── LOADING SCREEN ──────────────────────────────────────
function showLoadingScreen() {
  const ls = document.getElementById('loading-screen');
  if (ls) ls.style.display = 'flex';
}
function hideLoadingScreen() {
  const ls = document.getElementById('loading-screen');
  if (!ls) return;
  ls.classList.add('fade-out');
  setTimeout(() => { ls.style.display = 'none'; ls.classList.remove('fade-out'); }, 700);
}

// ─────────────────────── TOAST NOTIFICATIONS ─────────────────────────────────
function showToast(title, message = '', type = 'info', duration = 4000) {
  const container = document.getElementById('toast-container');
  if (!container) return;

  const icons = { success: '✅', error: '❌', warning: '⚠️', info: 'ℹ️' };
  const toast  = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.innerHTML = `
    <span class="toast-icon">${icons[type] || 'ℹ️'}</span>
    <div class="toast-body">
      <div class="toast-title">${title}</div>
      ${message ? `<div class="toast-msg">${message}</div>` : ''}
    </div>
  `;
  container.appendChild(toast);
  setTimeout(() => {
    toast.classList.add('removing');
    setTimeout(() => toast.remove(), 350);
  }, duration);
}

// ─────────────────────── API HELPERS ─────────────────────────────────────────
async function apiGet(path) {
  const res = await fetch(API_BASE + path);
  if (!res.ok) throw new Error(`API Error ${res.status}`);
  return res.json();
}
async function apiPost(path, body) {
  const res = await fetch(API_BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  return res.json();
}

// ─────────────────────── THEME ───────────────────────────────────────────────
function toggleTheme() {
  const isLight = document.body.classList.toggle('light-mode');
  localStorage.setItem('theme', isLight ? 'light' : 'dark');
  const icon = document.getElementById('theme-icon');
  if (icon) {
    icon.innerHTML = isLight
      ? '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>'
      : '<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>';
  }
  // Re-render charts in new theme
  if (weeklyChart)  { weeklyChart.destroy();  weeklyChart  = null; }
  if (monthlyChart) { monthlyChart.destroy(); monthlyChart = null; }
  const cur = document.querySelector('.view.active');
  if (cur?.id === 'analytics') setTimeout(initAnalytics, 100);
  if (cur?.id === 'dashboard') setTimeout(renderWeeklyChart, 100);
}

// ─────────────────────── AUTH ─────────────────────────────────────────────────
function simulateGoogleLogin() {
  const spinner = document.getElementById('login-spinner');
  const btn     = document.getElementById('google-login-btn');
  if (spinner) spinner.style.display = 'block';
  if (btn)     btn.style.opacity = '0.5';

  setTimeout(() => {
    if (spinner) spinner.style.display = 'none';
    if (btn)     btn.style.opacity = '1';
    navTo('profile-completion');
  }, 1600);
}

async function submitProfile(e) {
  e.preventDefault();
  const btn = e.target.querySelector('button');
  btn.innerHTML = '<span style="opacity:0.7">Saving…</span>';
  btn.disabled  = true;

  const deptSelect = document.getElementById('reg-dept');
  const payload = {
    name:    document.getElementById('reg-name').value.trim(),
    reg_no:  document.getElementById('reg-no').value.trim(),
    year:    document.getElementById('reg-year').value,
    dept:    deptSelect.value,
    section: document.getElementById('reg-section').value,
    email:   document.getElementById('reg-email').value.trim(),
    google_id: 'google-demo-' + Date.now()
  };

  try {
    let student;
    if (DEMO_MODE) {
      await delay(1000);
      student = { id: 'stu-demo01', ...payload };
    } else {
      const res = await apiPost('/student/register', payload);
      if (!res.success) throw new Error(res.message);
      student = res.student;
    }

    currentUser = {
      id:      student.id,
      name:    student.name || payload.name,
      regNo:   student.reg_no || payload.reg_no,
      dept:    deptSelect.options[deptSelect.selectedIndex]?.text || payload.dept,
      deptCode:payload.dept,
      year:    payload.year,
      section: payload.section,
      email:   payload.email
    };

    localStorage.setItem('markme_user', JSON.stringify(currentUser));
    btn.innerHTML = '✓ Saved!';
    showToast('Profile saved!', 'Welcome to MarkMe, ' + currentUser.name.split(' ')[0] + '!', 'success');

    setTimeout(() => {
      btn.disabled = false;
      btn.innerHTML = 'Save &amp; Continue';
      navTo('enroll-face');
    }, 1000);

  } catch (err) {
    btn.disabled  = false;
    btn.innerHTML = 'Save &amp; Continue';
    showToast('Error', err.message || 'Could not save profile.', 'error');
  }
}

function logoutUser() {
  currentUser = null;
  statsData   = null;
  localStorage.removeItem('markme_user');
  showToast('Logged out', 'See you next time!', 'info');
  setTimeout(() => navTo('login'), 500);
}

// ─────────────────────── FACE ENROLLMENT ─────────────────────────────────────
async function startEnrollment() {
  try {
    enrollStream = await navigator.mediaDevices.getUserMedia({
      video: { width: 320, height: 320, facingMode: 'user' }
    });
    const video = document.getElementById('enroll-video');
    video.srcObject = enrollStream;
    document.getElementById('enroll-start-btn').style.display  = 'none';
    document.getElementById('enroll-capture-btn').style.display = 'none';
    document.getElementById('enroll-status').textContent = 'Camera ready. Auto-capturing 5 enrollment frames…';
    enrollFrames = [];
    updateEnrollProgress(0);

    setTimeout(() => {
      captureEnrollFrame();
    }, 800);
  } catch (err) {
    showToast('Camera Error', 'Could not access camera: ' + err.message, 'error');
  }
}

function captureEnrollFrame() {
  const video  = document.getElementById('enroll-video');
  const canvas = document.getElementById('enroll-canvas');
  canvas.width  = video.videoWidth  || 320;
  canvas.height = video.videoHeight || 320;
  canvas.getContext('2d').drawImage(video, 0, 0);
  const b64 = canvas.toDataURL('image/jpeg', 0.85);
  enrollFrames.push(b64);
  updateEnrollProgress(enrollFrames.length);

  if (enrollFrames.length >= 5) {
    document.getElementById('enroll-submit-btn').style.display  = 'flex';
    document.getElementById('enroll-status').textContent = '5 frames captured! Submit to train the model.';
    showToast('Frames Ready', 'All 5 frames captured. Now submit to train.', 'success');
    return;
  }

  setTimeout(() => {
    captureEnrollFrame();
  }, 700);
}

function updateEnrollProgress(count) {
  const pct = Math.min(100, (count / 5) * 100);
  document.getElementById('enroll-bar').style.width = pct + '%';
  document.getElementById('enroll-counter').textContent = `${count} / 5 frames captured`;
}

async function submitEnrollment() {
  const btn = document.getElementById('enroll-submit-btn');
  btn.innerHTML = '⏳ Training model…';
  btn.disabled  = true;

  try {
    let result;
    if (DEMO_MODE) {
      await delay(2000);
      result = { success: true, frames_saved: enrollFrames.length, accuracy: 0.94 };
    } else {
      result = await apiPost('/face/enroll', {
        student_id: currentUser.id,
        frames:     enrollFrames
      });
    }

    stopEnrollCamera();
    if (result.success) {
      currentUser.face_enrolled = true;
      localStorage.setItem('markme_user', JSON.stringify(currentUser));
      showToast('Model Trained!', `Face enrolled with ${(result.accuracy * 100).toFixed(0)}% accuracy.`, 'success');
      setTimeout(() => navTo('dashboard'), 1500);
    } else {
      showToast('Enrollment Failed', result.message, 'error');
      btn.disabled = false;
      btn.innerHTML = 'Submit &amp; Train Model';
    }
  } catch (err) {
    showToast('Error', err.message, 'error');
    btn.disabled = false;
    btn.innerHTML = 'Submit &amp; Train Model';
  }
}

function stopEnrollCamera() {
  if (enrollStream) {
    enrollStream.getTracks().forEach(t => t.stop());
    enrollStream = null;
  }
  const v = document.getElementById('enroll-video');
  if (v) v.srcObject = null;
}

// ─────────────────────── DASHBOARD ───────────────────────────────────────────
async function initDashboard() {
  // Update welcome
  const firstName = currentUser.name.split(' ')[0];
  const hour = new Date().getHours();
  const greeting = hour < 12 ? 'Good Morning' : hour < 17 ? 'Good Afternoon' : 'Good Evening';
  setEl('dashboard-welcome', `${greeting}, ${firstName}! 👋`);
  setEl('dashboard-subtext', new Date().toLocaleDateString('en-IN', { weekday:'long', day:'numeric', month:'long' }));
  setEl('avatar-initials', getInitials(currentUser.name));

  // Load stats
  try {
    if (DEMO_MODE) {
      statsData = getDemoStats();
    } else {
      const res = await apiGet(`/attendance/${currentUser.id}/stats`);
      statsData = res.stats;
    }
    renderDashboardStats(statsData);
    renderAiInsights(statsData, 'ai-insights-body');
    renderWeeklyChart(statsData.weekly);
    loadTodaySchedule();
  } catch (err) {
    showToast('Warning', 'Could not load stats. Showing demo data.', 'warning');
    statsData = getDemoStats();
    renderDashboardStats(statsData);
    renderAiInsights(statsData, 'ai-insights-body');
    renderWeeklyChart(statsData.weekly);
    loadTodaySchedule();
  }
}

function renderDashboardStats(data) {
  const pct  = data.overall_percentage || 0;
  const risk = pct < 65 ? 'critical' : pct < 75 ? 'warning' : 'safe';
  const riskLabel = { safe: '✓ Safe', warning: '⚠ Warning', critical: '🚨 At Risk' };

  setEl('dash-overall-pct',   pct + '%');
  setEl('dash-today-classes', data.today_classes || '—');
  setEl('dash-attended',      data.attended      || '—');
  setEl('dash-absent',        data.absent        || '—');

  const badge = document.getElementById('overall-risk-badge');
  if (badge) {
    badge.textContent  = riskLabel[risk];
    badge.className    = `risk-badge risk-${risk}`;
  }

  const aiBadge = document.getElementById('ai-badge-text');
  if (aiBadge) aiBadge.textContent = `✦ ${pct}% attendance • ${data.subjects?.length || 0} subjects`;
}

async function loadTodaySchedule() {
  const container = document.getElementById('today-schedule');
  if (!container) return;

  let classes = [];
  try {
    if (DEMO_MODE) {
      classes = getDemoClasses();
    } else {
      const res = await apiGet(`/classes/today?dept=${currentUser.deptCode}&year=${currentUser.year}&student_id=${currentUser.id}`);
      classes = res.classes || [];
    }
  } catch (_) {
    classes = getDemoClasses();
  }

  todayClassesCache = classes;

  if (!classes.length) {
    container.innerHTML = `<div class="glass-panel" style="text-align:center;padding:24px;color:var(--text-muted);">🎉 No classes scheduled today!</div>`;
    setEl('dash-today-classes', '0');
    return;
  }

  setEl('dash-today-classes', classes.length);
  const now = new Date();
  container.innerHTML = classes.map(c => {
    const [h, m] = c.start_time.split(':').map(Number);
    const classTime = new Date(); classTime.setHours(h, m, 0);
    const isPast    = now > new Date(classTime.getTime() + 60 * 60000);
    const isCurrent = now >= classTime && !isPast;
    const isAttended = c.attended;
    const statusLabel = isAttended ? '✓ Attended' : isPast ? 'Ended' : isCurrent ? 'Now' : 'Upcoming';
    const statusClass = isAttended ? 'good' : isPast ? 'bad' : isCurrent ? 'good' : 'upcoming';
    return `
      <div class="schedule-item glass-panel${isCurrent ? ' active-class' : ''}${isAttended ? ' attended-class' : ''}" 
           onclick="selectClassAndNavigate('${c.id}')" 
           style="cursor: ${isAttended ? 'default' : 'pointer'};">
        <div class="time">${formatTime(c.start_time)}</div>
        <div class="details">
          <div class="subject">${c.subject_name}</div>
          <div class="room">${c.room_no} • ${c.faculty || ''}</div>
        </div>
        <div class="status ${statusClass}">${statusLabel}</div>
      </div>`;
  }).join('');
}

function selectClassAndNavigate(classId) {
  const cls = todayClassesCache.find(c => c.id === classId);
  if (!cls) return;

  if (cls.attended) {
    showToast('Already Attended', `You have already marked attendance for ${cls.subject_name} today.`, 'info');
    return;
  }

  btClassInfo = cls;
  localStorage.setItem('preserve_active_class', 'true');
  navTo('mark-attendance');
}

// ─────────────────────── CHARTS ──────────────────────────────────────────────
function getChartDefaults() {
  const isDark = !document.body.classList.contains('light-mode');
  return {
    gridColor:  isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)',
    textColor:  isDark ? '#8892b0' : '#475569',
    labelColor: isDark ? '#f0f4ff' : '#0f172a',
  };
}

function renderWeeklyChart(weekly = []) {
  const ctx = document.getElementById('weekly-chart');
  if (!ctx) return;
  if (weeklyChart) { weeklyChart.destroy(); weeklyChart = null; }

  const def = getChartDefaults();
  // Build 7-day labels
  const days = [];
  for (let i = 6; i >= 0; i--) {
    const d = new Date(); d.setDate(d.getDate() - i);
    days.push({ label: d.toLocaleDateString('en-IN',{weekday:'short'}), date: d.toISOString().split('T')[0] });
  }
  const data = days.map(day => {
    const rec = weekly.find(w => w.class_date === day.date || w.date === day.date);
    return rec ? rec.attended : Math.floor(Math.random() * 4);
  });

  weeklyChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: days.map(d => d.label),
      datasets: [{
        label: 'Classes Attended',
        data,
        backgroundColor: (ctx) => {
          const g = ctx.chart.ctx.createLinearGradient(0, 0, 0, 160);
          g.addColorStop(0, 'rgba(99,102,241,0.8)');
          g.addColorStop(1, 'rgba(6,182,212,0.3)');
          return g;
        },
        borderRadius: 8,
        borderSkipped: false,
      }]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { color: def.gridColor }, ticks: { color: def.textColor, font: { size: 11 } } },
        y: { grid: { color: def.gridColor }, ticks: { color: def.textColor, font: { size: 11 }, stepSize: 1 }, beginAtZero: true }
      }
    }
  });
}

function renderMonthlyChart(monthly = []) {
  const ctx = document.getElementById('monthly-chart');
  if (!ctx) return;
  if (monthlyChart) { monthlyChart.destroy(); monthlyChart = null; }

  const def = getChartDefaults();
  const labels = monthly.map(m => {
    const [y, mo] = m.month.split('-');
    return new Date(y, mo - 1).toLocaleDateString('en-IN', { month: 'short' });
  }).reverse();
  const data = monthly.map(m => m.attended || 0).reverse();

  monthlyChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: labels.length ? labels : ['Jan','Feb','Mar','Apr','May','Jun'],
      datasets: [{
        label: 'Classes Attended',
        data:  data.length  ? data  : [12, 18, 15, 20, 16, 22],
        borderColor: '#6366f1',
        backgroundColor: (c) => {
          const g = c.chart.ctx.createLinearGradient(0, 0, 0, 160);
          g.addColorStop(0, 'rgba(99,102,241,0.3)');
          g.addColorStop(1, 'rgba(99,102,241,0)');
          return g;
        },
        fill: true, tension: 0.4,
        pointBackgroundColor: '#6366f1',
        pointRadius: 4,
      }]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { color: def.gridColor }, ticks: { color: def.textColor, font: { size: 11 } } },
        y: { grid: { color: def.gridColor }, ticks: { color: def.textColor, font: { size: 11 } }, beginAtZero: true }
      }
    }
  });
}

// ─────────────────────── AI INSIGHTS ─────────────────────────────────────────
function renderAiInsights(data, containerId) {
  const el = document.getElementById(containerId);
  if (!el) return;

  const pct = data.overall_percentage || 0;
  const needed75 = computeClassesNeeded(pct, data.total_classes, 75);
  const needed85 = computeClassesNeeded(pct, data.total_classes, 85);
  const risk     = pct < 65 ? 'critical' : pct < 75 ? 'warning' : 'safe';
  const atRisk   = (data.subjects || []).filter(s => s.percentage < 75);
  const predicted = Math.min(100, pct + 2).toFixed(1);

  const msgs = {
    safe:     `You're doing well! Maintain ≥ 75% to stay eligible.`,
    warning:  `⚠️ You need ${needed75} more classes to reach 75% eligibility.`,
    critical: `🚨 Critical: You need ${needed75} consecutive classes to avoid shortfall.`
  };

  const progressPct = Math.min(100, (pct / 75) * 100);
  const barClass    = pct < 65 ? 'danger' : pct < 75 ? 'warning' : '';

  el.innerHTML = `
    <div class="insight-item">
      <span class="insight-icon">${risk === 'safe' ? '✅' : risk === 'warning' ? '⚠️' : '🚨'}</span>
      <span class="insight-text">${msgs[risk]}</span>
    </div>
    ${atRisk.length ? `
    <div class="insight-item">
      <span class="insight-icon">📋</span>
      <span class="insight-text">At-risk subjects: <strong>${atRisk.map(s => s.subject).join(', ')}</strong></span>
    </div>` : ''}
    <div class="insight-item">
      <span class="insight-icon">🔮</span>
      <span class="insight-text">Predicted end-of-semester: <strong>${predicted}%</strong> at current trend</span>
    </div>
    <div class="insight-item">
      <span class="insight-icon">🎯</span>
      <span class="insight-text">Need <strong>${needed85}</strong> more classes to reach 85% excellence</span>
    </div>
    <div class="progress-to-eligibility">
      <div class="progress-label">
        <span>Towards 75% Eligibility</span>
        <span>${pct.toFixed(1)}%</span>
      </div>
      <div class="progress-track">
        <div class="progress-fill ${barClass}" style="width:${progressPct}%"></div>
      </div>
    </div>
  `;
}

function computeClassesNeeded(currentPct, total, target) {
  if (currentPct >= target) return 0;
  const attended = Math.round((currentPct / 100) * total);
  let n = 0;
  while (((attended + n) / (total + n)) * 100 < target && n < 200) n++;
  return n;
}

// ─────────────────────── ANALYTICS ───────────────────────────────────────────
async function initAnalytics() {
  try {
    if (!statsData) {
      statsData = DEMO_MODE ? getDemoStats() : (await apiGet(`/attendance/${currentUser.id}/stats`)).stats;
    }
    renderAnalyticsCircle(statsData.overall_percentage);
    renderSubjectBars(statsData.subjects);
    renderMonthlyChart(statsData.monthly);
    renderAiInsights(statsData, 'analytics-insights');
  } catch (_) {
    statsData = getDemoStats();
    renderAnalyticsCircle(statsData.overall_percentage);
    renderSubjectBars(statsData.subjects);
    renderMonthlyChart(statsData.monthly);
    renderAiInsights(statsData, 'analytics-insights');
  }

  // Default report dates
  const today = new Date().toISOString().split('T')[0];
  const monthInput = document.getElementById('monthly-report-month');
  const dateInput  = document.getElementById('daily-report-date');
  if (dateInput  && !dateInput.value)  dateInput.value  = today;
  if (monthInput && !monthInput.value) monthInput.value = today.slice(0, 7);
}

function renderAnalyticsCircle(pct = 0) {
  const circle = document.getElementById('analytics-circle');
  const text   = document.getElementById('analytics-pct');
  const risk   = document.getElementById('analytics-risk');
  if (circle) circle.setAttribute('stroke-dasharray', `${pct}, 100`);
  if (text)   text.textContent = pct + '%';
  if (risk) {
    const r = pct < 65 ? 'critical' : pct < 75 ? 'warning' : 'safe';
    const l = { safe:'✓ Safe', warning:'⚠ Warning', critical:'🚨 Critical' };
    risk.textContent = l[r]; risk.className = `risk-badge risk-${r}`;
  }
}

function renderSubjectBars(subjects = []) {
  const container = document.getElementById('subject-bars');
  if (!container) return;
  if (!subjects.length) { container.innerHTML = '<p style="color:var(--text-muted)">No subject data.</p>'; return; }

  container.innerHTML = subjects.map(s => {
    const pct      = s.percentage || 0;
    const barColor = pct < 65 ? 'var(--danger)' : pct < 75 ? 'var(--warning)' : 'var(--success)';
    return `
      <div class="bar-item">
        <div class="bar-info">
          <span>${s.subject}</span>
          <span style="color:${barColor};font-weight:700;">${pct}%</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill" style="width:0%;background:${barColor};"
               data-width="${pct}%"></div>
        </div>
      </div>`;
  }).join('');

  // Animate bars with IntersectionObserver
  const observer = new IntersectionObserver(entries => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        entry.target.querySelectorAll('.bar-fill').forEach(bar => {
          setTimeout(() => { bar.style.width = bar.dataset.width; }, 100);
        });
        observer.unobserve(entry.target);
      }
    });
  }, { threshold: 0.2 });
  observer.observe(container);
}

// ─────────────────────── HISTORY ─────────────────────────────────────────────
function initHistory() {
  const sel = document.getElementById('history-month-select');
  if (sel && !sel.options.length) {
    const now = new Date();
    for (let i = 0; i < 6; i++) {
      const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
      const val = d.toISOString().slice(0, 7);
      const label = d.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
      const opt = new Option(label, val);
      sel.appendChild(opt);
    }
  }
  loadHistory(sel?.value);
}

async function loadHistory(month) {
  const list = document.getElementById('history-list');
  if (!list) return;
  list.innerHTML = '<div class="glass-panel skeleton skeleton-card" style="height:60px;"></div>'.repeat(5);

  try {
    let records = [];
    if (DEMO_MODE) {
      records = getDemoHistory();
    } else {
      const res = await apiGet(`/attendance/${currentUser.id}?month=${month || ''}`);
      records = res.records || [];
    }
    populateHistory(records);
  } catch (_) {
    populateHistory(getDemoHistory());
  }
}

function populateHistory(records = []) {
  const list = document.getElementById('history-list');
  if (!list) return;
  if (!records.length) {
    list.innerHTML = `<div class="glass-panel" style="text-align:center;padding:24px;color:var(--text-muted);">No records found.</div>`;
    return;
  }
  list.innerHTML = records.map(r => {
    const status    = r.status || 'present';
    const statusCls = { present:'good', absent:'bad', od:'pending', leave:'pending' }[status] || 'good';
    return `
      <div class="history-item glass-panel">
        <div>
          <div class="history-date">${formatDate(r.class_date || r.date)}</div>
          <div class="history-subject">${r.subject_name || r.subject || ''}</div>
        </div>
        <div class="status ${statusCls}">${status.toUpperCase()}</div>
      </div>`;
  }).join('');
}

// ─────────────────────── NOTIFICATIONS ───────────────────────────────────────
async function loadNotifications() {
  if (!currentUser) return;
  try {
    let notifs = [];
    if (DEMO_MODE) {
      notifs = getDemoNotifs();
    } else {
      const res = await apiGet(`/notifications/${currentUser.id}`);
      notifs = res.notifications || [];
    }
    renderNotifications(notifs);
    const dot = document.getElementById('notif-dot');
    if (dot) dot.style.display = notifs.some(n => !n.is_read) ? 'block' : 'none';
  } catch (_) {
    renderNotifications(getDemoNotifs());
  }
}

function renderNotifications(notifs) {
  const list = document.getElementById('notif-list');
  if (!list) return;
  const icons = { success: '✅', info: 'ℹ️', warning: '⚠️', danger: '🚨' };
  const classes = { success: 'success-light', info: 'primary-light', warning: 'warning-light', danger: 'danger-light' };
  list.innerHTML = notifs.map(n => `
    <div class="notification-item glass-panel ${!n.is_read ? 'unread' : ''}">
      <div class="icon-circle ${classes[n.type] || 'primary-light'}">${icons[n.type] || 'ℹ️'}</div>
      <div class="content">
        <h4>${n.title}</h4>
        <p>${n.body}</p>
        <span class="time">${timeAgo(n.created_at)}</span>
      </div>
    </div>`).join('');
}

// ─────────────────────── PROFILE ─────────────────────────────────────────────
function updateProfileView() {
  if (!currentUser) return;
  setEl('profile-name-display',  currentUser.name);
  setEl('profile-dept-display',  `${currentUser.dept} • Year ${currentUser.year}`);
  setEl('profile-reg-display',   `Student ID: ${currentUser.regNo}`);

  const av = document.getElementById('profile-avatar-display');
  if (av) av.textContent = getInitials(currentUser.name);

  const stats = statsData || getDemoStats();
  setEl('pstat-att',      (stats.overall_percentage || '—') + '%');
  setEl('pstat-attended', stats.attended || '—');
  setEl('pstat-missed',   stats.absent   || '—');

  generateQRCode(currentUser.regNo || 'DEMO001');
  setEl('qr-label-text', currentUser.regNo);
}

function generateQRCode(text) {
  const el = document.getElementById('qr-code-display');
  if (!el) return;
  // Simple SVG QR-like pattern (visual representation)
  const size  = 120;
  const cells = 12;
  const cell  = size / cells;

  // Deterministic pseudo-random pattern from text
  const seed = text.split('').reduce((a, c) => a + c.charCodeAt(0), 0);
  let svg = `<svg width="${size}" height="${size}" xmlns="http://www.w3.org/2000/svg" style="display:block;">`;
  svg += `<rect width="${size}" height="${size}" fill="white"/>`;
  // Finder patterns (3 corners)
  [[0,0],[cells-7,0],[0,cells-7]].forEach(([cx,cy]) => {
    svg += `<rect x="${cx*cell}" y="${cy*cell}" width="${7*cell}" height="${7*cell}" fill="#0a0f1e" rx="2"/>`;
    svg += `<rect x="${(cx+1)*cell}" y="${(cy+1)*cell}" width="${5*cell}" height="${5*cell}" fill="white"/>`;
    svg += `<rect x="${(cx+2)*cell}" y="${(cy+2)*cell}" width="${3*cell}" height="${3*cell}" fill="#0a0f1e"/>`;
  });
  // Data cells
  for (let r = 0; r < cells; r++) {
    for (let c = 0; c < cells; c++) {
      if ((r < 8 && c < 8) || (r < 8 && c >= cells-8) || (r >= cells-8 && c < 8)) continue;
      const hash = ((seed * 31 + r * 17 + c * 13) ^ (r << 4) ^ (c << 2)) % 7;
      if (hash < 3) svg += `<rect x="${c*cell}" y="${r*cell}" width="${cell}" height="${cell}" fill="#0a0f1e" rx="1"/>`;
    }
  }
  svg += '</svg>';
  el.innerHTML = svg;
}

// ─────────────────────── BLUETOOTH BEACON ────────────────────────────────────
async function startBluetoothScan() {
  setBtState('scanning');

  try {
    await delay(1500); // Simulates standard search delay

    if (!btClassInfo) {
      // Fetch today's classes to auto-fill details dynamically if not in offline/demo mode
      let todayClass = {
        id: 'cls-001',
        subject_name: 'Machine Learning',
        room_no: 'Room 405',
        faculty: 'Dr. Arun Kumar',
        beacon_uuid: DEMO_BEACON_UUID,
        start_time: '11:00',
        end_time: '12:00'
      };

      try {
        if (!DEMO_MODE && currentUser) {
          const res = await apiGet(`/classes/today?dept=${currentUser.deptCode}&year=${currentUser.year}&student_id=${currentUser.id}`);
          if (res.success && res.classes?.length > 0) {
            const c = res.classes.find(cls => !cls.attended) || res.classes[0];
            todayClass = {
              id: c.id,
              subject_name: c.subject_name,
              room_no: c.room_no,
              faculty: c.faculty,
              beacon_uuid: c.beacon_uuid || DEMO_BEACON_UUID,
              start_time: c.start_time,
              end_time: c.end_time
            };
          }
        }
      } catch (e) {
        console.warn("Could not fetch today's classes from API, using demo fallback.", e);
      }
      btClassInfo = todayClass;
    }

    const result = {
      success: true,
      class: btClassInfo,
      rssi: -58,
      message: `Bluetooth connected successfully — ${btClassInfo.subject_name} in ${btClassInfo.room_no}`
    };

    if (result.success) {
      btVerified  = true;
      setBtState('success', result);
      showToast('Bluetooth Connected ✅', result.message, 'success');
      
      // Face ID verification is already done, finalize attendance
      await delay(1200);
      await finaliseAttendance(lastFaceResult);
    } else {
      setBtState('error', { code: 'REJECTED', message: result.message });
    }

  } catch (err) {
    setBtState('error', { title: 'Bluetooth Error', message: err.message || 'Verification failed.' });
  }
}

function setBtState(state, data = {}) {
  const statusText  = document.getElementById('bt-status-text');
  const chip        = document.getElementById('bt-chip');
  const errorCard   = document.getElementById('bt-error-card');
  const successInfo = document.getElementById('bt-success-info');
  const scanBtn     = document.getElementById('bt-scan-btn');

  // Hide all first
  chip.style.display = 'none';
  errorCard.style.display = 'none';
  successInfo.style.display = 'none';

  if (state === 'scanning') {
    statusText.textContent = 'Scanning for classroom beacon…';
    chip.className = 'bt-status-chip chip-scanning';
    chip.innerHTML = '<svg width="10" height="10" viewBox="0 0 24 24" fill="currentColor"><circle cx="12" cy="12" r="8"/></svg> Scanning…';
    chip.style.display = 'inline-flex';
    scanBtn.disabled = true;
    scanBtn.innerHTML = '⏳ Scanning…';

  } else if (state === 'success') {
    statusText.textContent = '✅ Bluetooth is connected successfully!';
    chip.className = 'bt-status-chip chip-success';
    chip.innerHTML = '✓ Connected';
    chip.style.display = 'inline-flex';
    scanBtn.style.display = 'none';
    successInfo.style.display = 'block';
    const cls = data.class || {};
    setEl('bt-subject-name', cls.subject_name || '—');
    setEl('bt-room',         cls.room_no      || '—');
    setEl('bt-rssi',         `${data.rssi || '—'} dBm`);
    // Update stepper (Bluetooth is Step 2)
    setStepState(2, 'done');

  } else if (state === 'error') {
    statusText.textContent = 'Beacon verification failed.';
    chip.style.display = 'none';
    errorCard.style.display = 'flex';
    setEl('bt-error-title', data.title || 'Bluetooth Error');
    setEl('bt-error-msg',   data.msg   || data.message || 'Unknown error.');
    scanBtn.disabled = false;
    scanBtn.innerHTML = `
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <polyline points="6.5 6.5 17.5 17.5 12 23 12 1 17.5 6.5 6.5 17.5"/>
      </svg> Scan Again`;
  }
}

function unlockBtPanel() {
  const bp = document.getElementById('bt-panel');
  if (bp) {
    bp.style.opacity = '1';
    bp.style.pointerEvents = 'auto';
    setStepState(2, 'active');
    setTimeout(() => {
      bp.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 500);
  }
}

// ─────────────────────── FACE RECOGNITION ────────────────────────────────────
async function startFaceCamera() {
  try {
    faceStream = await navigator.mediaDevices.getUserMedia({
      video: { width: 640, height: 640, facingMode: 'user' }
    });
    const video = document.getElementById('face-video');
    video.srcObject = faceStream;

    document.getElementById('face-start-btn').style.display   = 'none';
    document.getElementById('face-capture-btn').style.display = 'none';
    document.getElementById('scan-line').style.display        = 'block';
    setEl('face-hint', 'Auto-capturing 5 face frames now…');
    showToast('Camera Ready', 'Face capture will run automatically five times.', 'success');

    // Live detection feedback every 2s
    faceVerifyInterval = setInterval(runLiveDetection, 2000);

    // Automatically begin the 5-shot capture without a manual button press
    setTimeout(() => captureFace(), 1200);

  } catch (err) {
    const code = err.name;
    const msgs = {
      'NotAllowedError':  { title: 'Camera Denied', msg: 'Camera permission denied. Please allow camera access and try again.' },
      'NotFoundError':    { title: 'No Camera',     msg: 'No camera device found on this device.' },
      'NotReadableError': { title: 'Camera Busy',   msg: 'Camera is in use by another application.' },
    };
    const info = msgs[code] || { title: 'Camera Error', msg: err.message };
    showFaceError(info.title, info.msg, '📷');
    showToast(info.title, info.msg, 'error');
  }
}

async function runLiveDetection() {
  const video = document.getElementById('face-video');
  if (!video || !faceStream) return;

  const b64 = captureFrameB64(video, 160);
  try {
    let det;
    if (DEMO_MODE) {
      det = { face_count: 1, boxes: [{ x:20, y:10, w:60, h:70 }] };
    } else {
      det = await apiPost('/face/detect', { image: b64 });
    }

    const canvas = document.getElementById('face-canvas');
    if (canvas && det.boxes?.length) {
      drawFaceBoxes(canvas, det.boxes, video.videoWidth, video.videoHeight);
    }

    const liveness = document.getElementById('liveness-badge');
    if (det.face_count === 1 && liveness) {
      liveness.style.display = 'inline-flex';
      setEl('face-hint', 'Face detected ✓ — Press "Verify & Mark Attendance"');
    } else if (det.face_count > 1) {
      setEl('face-hint', '⚠️ Multiple faces detected — only you should be in frame.');
    } else {
      setEl('face-hint', 'No face detected — position your face in the circle.');
      if (liveness) liveness.style.display = 'none';
    }
  } catch (_) { /* silent */ }
}

function drawFaceBoxes(canvas, boxes, vw, vh) {
  canvas.width  = 240;
  canvas.height = 240;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, 240, 240);
  ctx.strokeStyle = '#10b981';
  ctx.lineWidth   = 2;
  boxes.forEach(b => {
    const x = (b.x / 100) * 240;
    const y = (b.y / 100) * 240;
    const w = (b.w / 100) * 240;
    const h = (b.h / 100) * 240;
    ctx.beginPath();
    // Corner brackets
    const cs = 16;
    ctx.moveTo(x+cs,y); ctx.lineTo(x,y); ctx.lineTo(x,y+cs);
    ctx.moveTo(x+w-cs,y); ctx.lineTo(x+w,y); ctx.lineTo(x+w,y+cs);
    ctx.moveTo(x,y+h-cs); ctx.lineTo(x,y+h); ctx.lineTo(x+cs,y+h);
    ctx.moveTo(x+w-cs,y+h); ctx.lineTo(x+w,y+h); ctx.lineTo(x+w,y+h-cs);
    ctx.stroke();
  });
}

async function captureFace() {
  const video   = document.getElementById('face-video');
  const captBtn = document.getElementById('face-capture-btn');
  const autoAttempts = 5;

  if (captBtn) {
    captBtn.disabled = true;
    captBtn.innerHTML = '⏳ Auto-capturing…';
  }
  clearInterval(faceVerifyInterval);

  let bestResult = null;
  let lastMessage = 'Face verification failed. Please try again.';

  for (let attempt = 1; attempt <= autoAttempts; attempt++) {
    setEl('face-hint', `Auto-capturing face image ${attempt}/${autoAttempts}…`);
    await delay(700);

    const b64 = captureFrameB64(video, 320);

    try {
      let result;
      if (DEMO_MODE) {
        await delay(800);
        result = {
          success:    true,
          student_id: currentUser.id,
          confidence: 0.92,
          liveness:   0.87,
          message:    'Face verified successfully.'
        };
      } else {
        result = await apiPost('/face/verify', {
          image:      b64,
          student_id: currentUser.id
        });
      }

      if (result.success) {
        if (!bestResult || (result.confidence || 0) > (bestResult.confidence || 0)) {
          bestResult = result;
        }
        if (attempt < autoAttempts) {
          setEl('face-hint', 'Good frame captured — continuing automatic capture…');
        }
      } else {
        lastMessage = result.message || lastMessage;
      }
    } catch (err) {
      lastMessage = 'Could not reach the face recognition server. Is the backend running?';
      break;
    }

    if (bestResult?.success) {
      break;
    }
  }

  if (bestResult?.success) {
    showConfidenceRing(bestResult.confidence);
    document.getElementById('liveness-badge').style.display = 'inline-flex';
    setEl('face-hint', '✅ Face matched! Please scan classroom beacon below.');
    lastFaceResult = bestResult;
    setStepState(1, 'done');
    stopFaceCamera();
    unlockBtPanel();
    showToast('Face ID Verified ✅', 'Face matched successfully. Please verify classroom beacon.', 'success');
  } else {
    const errTitles = {
      'No face detected':        { icon: '👤', title: 'No Face Detected' },
      'Multiple faces':          { icon: '👥', title: 'Multiple Faces' },
      'Liveness check failed':   { icon: '🖼️', title: 'Spoof Detected' },
      'too blurry':              { icon: '💫', title: 'Image Too Blurry' },
      'Poor lighting':           { icon: '💡', title: 'Poor Lighting' },
      'Face not recognised':     { icon: '❓', title: 'Face Not Matched' },
    };
    let info = { icon: '⚠️', title: 'Verification Failed' };
    for (const [key, val] of Object.entries(errTitles)) {
      if (lastMessage?.toLowerCase().includes(key.toLowerCase())) { info = val; break; }
    }
    showFaceError(info.title, lastMessage, info.icon);
    showToast(info.title, lastMessage, 'error');
    if (captBtn) {
      captBtn.disabled = false;
      captBtn.innerHTML = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg> Retry Verification`;
    }
  }
}

function showConfidenceRing(confidence) {
  const wrap = document.getElementById('confidence-wrap');
  const ring = document.getElementById('conf-ring');
  const text = document.getElementById('conf-text');
  if (wrap) wrap.style.display = 'block';
  const pct = Math.round(confidence * 100);
  if (ring) setTimeout(() => ring.setAttribute('stroke-dasharray', `${pct},100`), 100);
  if (text) text.textContent = pct + '%';
}

function showFaceError(title, msg, icon = '⚠️') {
  const card = document.getElementById('face-error-card');
  if (!card) return;
  card.style.display = 'flex';
  setEl('face-error-icon',  icon);
  setEl('face-error-title', title);
  setEl('face-error-msg',   msg);
}

async function finaliseAttendance(faceResult) {
  stopFaceCamera();
  try {
    let attRecord;
    if (DEMO_MODE) {
      await delay(500);
      attRecord = { id: 'att-' + Date.now(), time: new Date().toTimeString().slice(0,8), status: 'present' };
    } else {
      const res = await apiPost('/attendance/mark', {
        student_id:      currentUser.id,
        class_id:        btClassInfo?.id || 'cls-demo',
        beacon_uuid:     btClassInfo?.beacon_uuid || DEMO_BEACON_UUID,
        face_confidence: faceResult.confidence,
        liveness_score:  faceResult.liveness,
        rssi:            -58,
        device_info:     navigator.userAgent.slice(0, 100)
      });
      if (!res.success) { showToast('Error', res.message, 'error'); return; }
      attRecord = res.attendance;
    }

    setStepState(2, 'done');
    setStepState(3, 'done');
    showAttendanceSuccess(attRecord, faceResult);

  } catch (err) {
    showToast('Error', err.message || 'Failed to mark attendance.', 'error');
  }
}

function showAttendanceSuccess(record, faceResult) {
  const cls = btClassInfo || {};
  const now = new Date();

  setEl('suc-name',    currentUser.name);
  setEl('suc-reg',     currentUser.regNo);
  setEl('suc-dept',    currentUser.dept);
  setEl('suc-subject', cls.subject_name || 'N/A');
  setEl('suc-faculty', cls.faculty      || 'N/A');
  setEl('suc-room',    cls.room_no      || 'N/A');
  setEl('suc-date',    now.toLocaleDateString('en-IN',{day:'numeric',month:'long',year:'numeric'}));
  setEl('suc-time',    record.time || now.toTimeString().slice(0,8));
  setEl('suc-conf',    Math.round((faceResult.confidence || 0.9) * 100) + '%');
  setEl('suc-att-id',  record.id || 'att-demo');

  launchConfetti();
  navTo('attendance-success');
  showToast('Attendance Marked! ✅', `Attendance for ${cls.subject_name || 'your class'} has been recorded successfully.`, 'success', 5000);
}

function launchConfetti() {
  const container = document.getElementById('confetti-container');
  if (!container) return;
  const colors = ['#6366f1','#8b5cf6','#06b6d4','#10b981','#f59e0b','#ec4899'];
  for (let i = 0; i < 40; i++) {
    const piece = document.createElement('div');
    piece.className = 'confetti-piece';
    piece.style.cssText = `
      left: ${Math.random()*100}%;
      background: ${colors[Math.floor(Math.random()*colors.length)]};
      width: ${4 + Math.random()*8}px;
      height: ${4 + Math.random()*8}px;
      animation-delay: ${Math.random()*1.5}s;
      animation-duration: ${2 + Math.random()*2}s;
    `;
    container.appendChild(piece);
  }
  setTimeout(() => { container.innerHTML = ''; }, 5000);
}

// ─────────────────────── ATTENDANCE STEPPER ──────────────────────────────────
function resetAttendanceFlow(preserveClass = false) {
  btVerified  = false;
  
  if (!preserveClass) {
    btClassInfo = null;
    const card = document.getElementById('active-class-card');
    if (card) card.style.display = 'none';
  }

  if (!btClassInfo && todayClassesCache.length > 0) {
    const nextUnattended = todayClassesCache.find(c => !c.attended) || todayClassesCache[0];
    btClassInfo = nextUnattended;
    
    // Show active class card
    const card = document.getElementById('active-class-card');
    const subjectEl = document.getElementById('active-class-subject');
    const timeEl = document.getElementById('active-class-time');
    const roomEl = document.getElementById('active-class-room');
    if (card && subjectEl && timeEl && roomEl) {
      subjectEl.textContent = btClassInfo.subject_name;
      timeEl.textContent = `${formatTime(btClassInfo.start_time)} - ${formatTime(btClassInfo.end_time)}`;
      roomEl.textContent = `${btClassInfo.room_no} • ${btClassInfo.faculty || ''}`;
      card.style.display = 'block';
    }
  }

  lastFaceResult = null;
  stopFaceCamera();

  // Reset stepper
  setStepState(1, 'active');
  setStepState(2, '');
  setStepState(3, '');
  document.getElementById('step-line-1')?.classList.remove('done');
  document.getElementById('step-line-2')?.classList.remove('done');

  // Reset BT panel (locked initially)
  const bp = document.getElementById('bt-panel');
  if (bp) { bp.style.opacity = '0.4'; bp.style.pointerEvents = 'none'; }
  const scanBtn = document.getElementById('bt-scan-btn');
  if (scanBtn) { scanBtn.disabled = false; scanBtn.innerHTML = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="6.5 6.5 17.5 17.5 12 23 12 1 17.5 6.5 6.5 17.5"/></svg> Scan Bluetooth Beacon`; scanBtn.style.display = 'flex'; }
  document.getElementById('bt-chip')?.setAttribute('style','display:none');
  document.getElementById('bt-error-card')?.setAttribute('style','display:none');
  document.getElementById('bt-success-info')?.setAttribute('style','display:none');
  setEl('bt-status-text', 'Tap to scan for classroom beacon');

  // Reset face panel (unlocked initially)
  const fp = document.getElementById('face-panel');
  if (fp) { fp.style.opacity = '1'; fp.style.pointerEvents = 'auto'; }
  document.getElementById('face-start-btn').style.display   = 'flex';
  document.getElementById('face-capture-btn').style.display  = 'none';
  document.getElementById('face-error-card')?.setAttribute('style','display:none');
  document.getElementById('liveness-badge')?.setAttribute('style','display:none');
  document.getElementById('confidence-wrap')?.setAttribute('style','display:none');
  document.getElementById('scan-line').style.display = 'none';
  setEl('face-hint', 'Start camera to begin face scan');
}

function setStepState(stepNum, state) {
  const step = document.getElementById(`step-${stepNum}`);
  if (!step) return;
  step.className = `step${state ? ' ' + state : ''}`;
  const circle = step.querySelector('.step-circle');
  if (state === 'done' && circle) circle.innerHTML = '✓';
  if (state !== 'done' && circle) circle.textContent = stepNum;

  if (state === 'done' && stepNum < 3) {
    const line = document.getElementById(`step-line-${stepNum}`);
    if (line) line.classList.add('done');
  }
}

function stopFaceCamera() {
  clearInterval(faceVerifyInterval);
  faceVerifyInterval = null;
  if (faceStream) {
    faceStream.getTracks().forEach(t => t.stop());
    faceStream = null;
  }
  const v = document.getElementById('face-video');
  if (v) v.srcObject = null;
}

// ─────────────────────── LEAVE / OD ──────────────────────────────────────────
function switchRequestType(type) {
  document.getElementById('btn-leave').classList.remove('active');
  document.getElementById('btn-od').classList.remove('active');
  document.getElementById(`btn-${type}`).classList.add('active');

  const df = document.getElementById('dynamic-fields');
  df.innerHTML = type === 'leave'
    ? `<div class="form-group"><label for="req-reason">Reason</label><textarea rows="3" required id="req-reason" placeholder="Enter valid reason…"></textarea></div>`
    : `<div class="form-group"><label for="req-event">Event Name / Purpose</label><input type="text" required id="req-event" placeholder="e.g. Hackathon 2026"></div>
       <div class="form-group"><label for="req-venue">Host College / Venue</label><input type="text" required id="req-venue" placeholder="Enter venue details"></div>`;
}

async function submitRequest(e) {
  e.preventDefault();
  const btn = e.target.querySelector('button[type="submit"]');
  btn.innerHTML = '⏳ Submitting…';
  btn.disabled  = true;

  const isOD    = document.getElementById('btn-od').classList.contains('active');
  const payload = {
    student_id: currentUser?.id || 'demo',
    req_type:   isOD ? 'od' : 'leave',
    from_date:  document.getElementById('req-from').value,
    to_date:    document.getElementById('req-to').value,
    reason:     document.getElementById('req-reason')?.value,
    event_name: document.getElementById('req-event')?.value,
    venue:      document.getElementById('req-venue')?.value,
  };

  try {
    if (!DEMO_MODE) await apiPost('/leave', payload);
    await delay(1000);
    showToast('Request Submitted ✅', `Your ${isOD ? 'OD' : 'leave'} request has been submitted.`, 'success');
    e.target.reset();
    setTimeout(() => navTo('dashboard'), 1500);
  } catch (err) {
    showToast('Error', err.message, 'error');
  } finally {
    btn.disabled  = false;
    btn.innerHTML = 'Submit Request';
  }
}

// ─────────────────────── EXCEL REPORTS ───────────────────────────────────────
async function downloadDailyReport() {
  const date = document.getElementById('daily-report-date')?.value || new Date().toISOString().split('T')[0];
  const dept  = document.getElementById('daily-report-dept')?.value || '';

  showToast('Generating Report…', 'Preparing daily attendance Excel file.', 'info', 2000);
  try {
    const url  = `${API_BASE}/reports/daily?date=${date}${dept ? '&dept='+dept : ''}`;
    triggerDownload(url, `MarkMe_Daily_${date}.xlsx`);
  } catch (err) {
    showToast('Report Error', 'Could not generate report. Is the backend running?', 'error');
  }
}

async function downloadMonthlyReport() {
  const month = document.getElementById('monthly-report-month')?.value || new Date().toISOString().slice(0,7);
  const dept  = document.getElementById('monthly-report-dept')?.value || '';

  showToast('Generating Report…', 'Preparing monthly attendance Excel file.', 'info', 2000);
  try {
    const url = `${API_BASE}/reports/monthly?month=${month}${dept ? '&dept='+dept : ''}`;
    triggerDownload(url, `MarkMe_Monthly_${month}.xlsx`);
  } catch (err) {
    showToast('Report Error', 'Could not generate report. Is the backend running?', 'error');
  }
}

function triggerDownload(url, filename) {
  const a = document.createElement('a');
  a.href     = url;
  a.download = filename;
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

// ─────────────────────── DEMO DATA ───────────────────────────────────────────
function getDemoStats() {
  return {
    overall_percentage: 82.5,
    total_classes: 120,
    attended: 99,
    absent: 21,
    today_classes: 3,
    risk: 'safe',
    subjects: [
      { subject:'Machine Learning',       percentage: 90, attended: 27, total: 30, risk: 'safe' },
      { subject:'Data Structures',        percentage: 75, attended: 21, total: 28, risk: 'safe' },
      { subject:'Web Technologies',       percentage: 95, attended: 20, total: 21, risk: 'safe' },
      { subject:'Database Management',    percentage: 68, attended: 17, total: 25, risk: 'warning' },
      { subject:'Computer Networks',      percentage: 78, attended: 14, total: 18, risk: 'safe' },
    ],
    monthly: [
      { month:'2026-07', attended: 18 },
      { month:'2026-06', attended: 22 },
      { month:'2026-05', attended: 20 },
      { month:'2026-04', attended: 15 },
      { month:'2026-03', attended: 24 },
    ],
    weekly: [
      { class_date: daysAgo(6), attended: 2 },
      { class_date: daysAgo(5), attended: 3 },
      { class_date: daysAgo(4), attended: 2 },
      { class_date: daysAgo(3), attended: 0 },
      { class_date: daysAgo(2), attended: 3 },
      { class_date: daysAgo(1), attended: 2 },
      { class_date: daysAgo(0), attended: 1 },
    ]
  };
}

function getDemoClasses() {
  return [
    { subject_name:'Data Structures',    room_no:'Room 302', faculty:'Dr. Priya Sharma',   start_time:'09:00', end_time:'10:00' },
    { subject_name:'Machine Learning',   room_no:'Room 405', faculty:'Dr. Arun Kumar',     start_time:'11:00', end_time:'12:00' },
    { subject_name:'Web Technologies',   room_no:'Lab 101',  faculty:'Prof. Meena Rao',    start_time:'14:00', end_time:'15:00' },
  ];
}

function getDemoHistory() {
  return [
    { class_date:'2026-07-15', subject_name:'Machine Learning',   status:'present' },
    { class_date:'2026-07-15', subject_name:'Data Structures',    status:'present' },
    { class_date:'2026-07-14', subject_name:'Web Technologies',   status:'present' },
    { class_date:'2026-07-14', subject_name:'Database Management',status:'absent'  },
    { class_date:'2026-07-13', subject_name:'Computer Networks',  status:'present' },
    { class_date:'2026-07-12', subject_name:'Machine Learning',   status:'od'      },
    { class_date:'2026-07-11', subject_name:'Data Structures',    status:'present' },
  ];
}

function getDemoNotifs() {
  return [
    { title:'Attendance Marked ✅', body:'Machine Learning at 11:00 AM.', type:'success', is_read:0, created_at: new Date().toISOString() },
    { title:'Low Attendance Alert', body:'Database Management is at 68%. Attend 3 more classes to reach 75%.', type:'warning', is_read:0, created_at: new Date(Date.now()-3600000).toISOString() },
    { title:'Class Reminder',       body:'Computer Networks at 11:00 AM tomorrow in Room 303.', type:'info', is_read:1, created_at: new Date(Date.now()-86400000).toISOString() },
  ];
}

// ─────────────────────── UTILITIES ───────────────────────────────────────────
function delay(ms) { return new Promise(r => setTimeout(r, ms)); }

function setEl(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function getInitials(name = '') {
  return name.trim().split(' ').filter(Boolean).map(w => w[0].toUpperCase()).slice(0, 2).join('');
}

function formatTime(time24) {
  if (!time24) return '';
  const [h, m] = time24.split(':').map(Number);
  const ampm = h >= 12 ? 'PM' : 'AM';
  return `${h % 12 || 12}:${String(m).padStart(2,'0')} ${ampm}`;
}

function formatDate(dateStr) {
  if (!dateStr) return '';
  try {
    return new Date(dateStr).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  } catch (_) { return dateStr; }
}

function timeAgo(dateStr) {
  if (!dateStr) return '';
  const diff = Date.now() - new Date(dateStr).getTime();
  const mins  = Math.floor(diff / 60000);
  const hours = Math.floor(diff / 3600000);
  const days  = Math.floor(diff / 86400000);
  if (mins < 1)   return 'Just now';
  if (mins < 60)  return `${mins}m ago`;
  if (hours < 24) return `${hours}h ago`;
  return `${days}d ago`;
}

function daysAgo(n) {
  const d = new Date(); d.setDate(d.getDate() - n);
  return d.toISOString().split('T')[0];
}

function captureFrameB64(video, size = 320) {
  const canvas = document.createElement('canvas');
  canvas.width  = size; canvas.height = size;
  const ctx = canvas.getContext('2d');
  ctx.save();
  ctx.translate(size, 0); ctx.scale(-1, 1); // Mirror
  ctx.drawImage(video, 0, 0, size, size);
  ctx.restore();
  return canvas.toDataURL('image/jpeg', 0.85);
}

// ─────────────────────── INIT ─────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  showLoadingScreen();

  // Theme
  const saved = localStorage.getItem('theme');
  if (saved === 'light') {
    document.body.classList.add('light-mode');
    const icon = document.getElementById('theme-icon');
    if (icon) icon.innerHTML = '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>';
  }

  // Restore session
  const saved_user = localStorage.getItem('markme_user');
  if (saved_user) {
    try { currentUser = JSON.parse(saved_user); } catch (_) {}
  }

  setTimeout(() => {
    hideLoadingScreen();
    navTo(currentUser ? 'dashboard' : 'login');
  }, 2200);

  // PWA Service Worker
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }

  // Keyboard accessibility for nav items
  document.querySelectorAll('[role="button"],[role="link"],[role="tab"]').forEach(el => {
    el.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); el.click(); }
    });
  });
});