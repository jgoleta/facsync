(() => {
  'use strict';
  document.documentElement.classList.add('faculty-navigation-shell');
  function block(className, children = []) {
    const node = document.createElement('div');
    node.className = className;
    children.forEach(child => node.append(child));
    return node;
  }
  function shape(className = '') {
    const node = document.createElement('div');
    node.className = `faculty-skeleton-shape ${className}`.trim();
    return node;
  }
  function schedulePage() {
    const days = Array.from({ length: 42 }, (_, index) => {
      const cell = block('faculty-skeleton-day', [shape('day-label')]);
      if (index > 8 && index % 4 !== 1 && index % 7 !== 3) {
        cell.append(block(`faculty-skeleton-event event-${index % 3}`, [shape(), shape('short')]));
        if (index % 5 === 0) cell.append(block('faculty-skeleton-event secondary', [shape()]));
      }
      return cell;
    });
    const activities = Array.from({ length: 6 }, (_, i) => block('faculty-skeleton-activity', [shape('activity-dot'), shape(i % 2 ? 'activity-line medium' : 'activity-line')]));
    return block('faculty-skeleton-layout schedule-page', [
      block('faculty-skeleton-schedule-card', [
        block('faculty-skeleton-schedule-heading', [block('faculty-skeleton-heading-copy', [shape('eyebrow'), shape('title'), shape('subtitle')]), block('faculty-skeleton-calendar-controls', [shape('sync'), shape('select'), shape('select')])]),
        block('faculty-skeleton-view-tabs', [shape('active'), shape(), shape()]),
        block('faculty-skeleton-calendar-grid', days)
      ]),
      block('faculty-skeleton-activities-card', [
        block('faculty-skeleton-activities-heading', [shape('eyebrow'), shape('sidebar-title'), shape('subtitle')]),
        block('faculty-skeleton-activities-list', activities),
        block('faculty-skeleton-activities-actions', [shape(), shape(), shape(), shape(), shape('link'), shape('link')])
      ])
    ]);
  }
  function studentSchedulePage() {
    const days = Array.from({ length: 35 }, (_, index) => {
      const cell = block('student-schedule-day', [shape('day-label')]);
      if (index > 6 && index % 4 !== 1) {
        cell.append(block('student-schedule-event', [shape(), shape('short')]));
      }
      return cell;
    });
    return block('faculty-skeleton-layout student-schedule-layout', [
      block('student-schedule-card', [
        block('student-schedule-header', [
          block('student-schedule-heading', [shape('eyebrow'), shape('schedule-title'), shape('schedule-subtitle')]),
          block('student-schedule-faculty', [shape('faculty-avatar'), block('faculty-copy', [shape('faculty-name'), shape('faculty-status')]), shape('notify-button')]),
        ]),
        block('student-schedule-controls', [shape('view-button active'), shape('view-button'), shape('view-button')]),
        block('student-schedule-calendar', days),
      ]),
      block('student-schedule-sidebar', [
        block('student-schedule-note', [shape('note-icon'), block('note-copy', [shape('note-label'), shape('note-line'), shape('note-line short')])]),
        block('student-schedule-legend', [shape('legend-kicker'), shape('legend-title'), shape('legend-copy'), block('legend-items', [shape(), shape(), shape()])]),
        block('student-schedule-queue', [shape('queue-title'), shape('queue-copy'), shape('queue-status'), shape('queue-button')]),
        block('student-schedule-actions', [shape('action-button'), shape('action-link')]),
      ]),
    ]);
  }
  function dashboardPage() {
    const statuses = ['available', 'busy', 'virtual', 'leave', 'unavailable'].map(type => shape(`status-${type}`));
    const metrics = Array.from({ length: 3 }, () => block('faculty-skeleton-metric', [shape('metric-value'), shape('metric-label')]));
    return block('faculty-skeleton-layout dashboard-page', [
      block('faculty-skeleton-dashboard-main', [
        block('faculty-skeleton-welcome', [shape('eyebrow'), shape('welcome-title'), shape('subtitle')]),
        block('faculty-skeleton-status-panel', [shape('section-title'), shape('section-copy'), block('faculty-skeleton-statuses', statuses), block('faculty-skeleton-inputs', [shape(), shape()]), block('faculty-skeleton-status-actions', [block('faculty-skeleton-status-mode', [shape(), shape('mode-button')]), shape('update-button')])]),
        block('faculty-skeleton-requests-panel', [block('requests-heading', [block('requests-title-copy', [shape('section-title'), shape('subtitle')]), block('request-heading-actions', [shape('count-pill'), shape('small-action'), shape('small-action'), shape('small-action')])])])
      ]),
      block('faculty-skeleton-dashboard-aside', [
        block('aside-section', [shape('eyebrow'), shape('section-title'), shape('status-badge'), shape('aside-copy')]),
        block('aside-section', [shape('section-title'), block('faculty-skeleton-metrics', metrics)]),
        block('aside-section aside-links', [shape(), shape()]),
        block('aside-section', [shape('aside-button'), shape('aside-button'), shape('aside-button')])
      ])
    ]);
  }
  function profilePage() {
    const detailFields = Array.from({ length: 5 }, (_, index) => block('faculty-skeleton-profile-field', [shape('field-label'), block('field-value', [shape(index % 2 ? 'medium' : '')])]));
    const syncOptions = [block('faculty-skeleton-sync-preference', [shape('medium'), shape('short'), shape('short')])];
    const shortcuts = Array.from({ length: 3 }, () => block('faculty-skeleton-shortcut', [shape(), shape('arrow')]));
    return block('faculty-skeleton-layout profile-page', [
      block('faculty-skeleton-profile-header', [block('profile-header-copy', [shape('eyebrow'), shape('profile-title'), shape('subtitle')]), shape('account-badge')]),
      block('faculty-skeleton-profile-grid', [
        block('faculty-skeleton-personal-card', [
          block('profile-identity', [shape('profile-avatar'), block('identity-copy', [shape('eyebrow'), shape('identity-name'), shape('identity-college')])]),
          block('personal-details', [block('details-heading', [block('details-heading-copy', [shape('eyebrow'), shape('section-title')]), shape('details-caption')]), block('profile-fields', detailFields)]),
          block('biography-section', [shape('section-title'), shape('section-copy'), shape('biography-line'), shape('biography-line medium'), shape('biography-line short')])
        ]),
        block('faculty-skeleton-profile-aside', [
          block('integration-card', [block('aside-heading', [shape('eyebrow'), shape('section-title')]), block('calendar-connection', [shape('calendar-icon'), block('connection-copy', [shape('medium'), shape('connection-status')]), shape('connect-button')]), ...syncOptions]),
          block('shortcuts-card', [block('aside-heading', [shape('eyebrow'), shape('section-title')]), ...shortcuts])
        ])
      ])
    ]);
  }
  function queuePage() {
    const queueItems = Array.from({ length: 3 }, () => block('faculty-skeleton-queue-item', [
      block('queue-item-copy', [shape('queue-item-title'), shape('queue-item-meta'), shape('queue-item-note')]),
      block('queue-item-actions', [shape(), shape()]),
    ]));
    return block('faculty-skeleton-layout queue-page', [
      block('queue-page-heading', [
        block('queue-heading-copy', [shape('eyebrow'), shape('queue-title'), shape('queue-subtitle')]),
        block('queue-page-actions', [shape('queue-toggle'), shape('queue-button'), shape('queue-button')]),
      ]),
      block('queue-overview-skeleton', [
        block('queue-overview-panel availability', [shape('overview-icon'), block('overview-copy', [shape('overview-label'), shape('overview-value')])]),
        block('queue-overview-panel', [shape('overview-label'), shape('overview-stat')]),
        block('queue-overview-panel overview-update', [shape('overview-label'), shape('overview-value'), shape('overview-note')]),
      ]),
      block('queue-card-skeleton', [
        block('queue-card-heading', [shape('section-title'), shape('section-copy')]),
        ...queueItems,
      ]),
    ]);
  }
  function studentHomePage() {
    return block('student-home-layout', [
      block('student-home-intro', [
        block('student-home-intro-copy', [shape('eyebrow'), shape('welcome-title'), shape('intro-text'), shape('intro-text medium')]),
        block('student-home-visual', [shape('visual-chip'), shape('visual-stat'), shape('visual-stat'), shape('visual-stat')]),
        block('student-home-announcement', [shape('announcement-title'), block('student-home-announcement-copy', [shape('announcement-icon'), shape('announcement-text'), shape('announcement-text medium'), shape('announcement-meta')])])
      ]),
      block('student-home-content', [
        block('student-home-actions', [block('student-home-actions-heading', [shape('section-title'), shape('section-copy')]), ...Array.from({ length: 2 }, () => block('student-home-action-card', [block('student-home-action-heading', [shape('action-icon'), shape('action-title')]), shape('action-copy'), shape('action-copy medium'), block('student-home-action-footer', [shape('action-link'), shape('action-arrow')])]))]),
        block('student-home-selected', [block('student-home-selected-heading', [shape('section-title'), shape('section-copy')]), ...Array.from({ length: 5 }, () => block('student-home-selected-row', [shape('faculty-avatar'), block('faculty-name-copy', [shape('faculty-name'), shape('faculty-college')]), shape('faculty-status')]))])
      ])
    ]);
  }
  function studentProfilePage() {
    const fields = Array.from({ length: 6 }, (_, index) => block('student-profile-field', [shape('field-label'), shape(index % 2 ? 'field-value short' : 'field-value')]));
    return block('student-profile-layout', [
      block('student-profile-header', [block('student-profile-heading', [shape('eyebrow'), shape('profile-title'), shape('profile-copy')]), shape('account-badge')]),
      block('student-profile-grid', [
        block('student-profile-card', [block('student-profile-identity', [shape('profile-avatar'), block('identity-copy', [shape('identity-label'), shape('identity-name'), shape('identity-school')])]), block('student-profile-card-heading', [shape('section-title'), shape('section-copy')]), block('student-profile-fields', fields)]),
        block('student-profile-aside', [block('student-profile-card profile-setup', [shape('section-title'), shape('section-copy'), shape('profile-link')]), block('student-profile-card', [shape('section-title'), ...Array.from({ length: 3 }, () => shape('profile-link'))])])
      ])
    ]);
  }
  function studentWalkInPage() {
    return block('student-walkin-layout', [shape('eyebrow'), shape('walkin-title'), block('student-walkin-card', [block('walkin-card-heading', [shape('walkin-card-title'), shape('walkin-status')]), shape('walkin-copy'), block('walkin-details', [shape('walkin-detail'), shape('walkin-detail'), shape('walkin-detail')]), block('walkin-actions', [shape('walkin-button'), shape('walkin-button')])]), shape('walkin-return')]);
  }
  function studentDashboardPage() {
    const facultyCards = Array.from({ length: 4 }, () => block('student-faculty-card', [
      block('student-faculty-identity', [shape('faculty-avatar'), block('student-faculty-name-copy', [shape('faculty-name'), shape('faculty-college')])]),
      block('student-faculty-status', [shape('status-dot'), shape('status-label')]),
      shape('faculty-note'),
      shape('faculty-meta'),
      shape('faculty-action')
    ]));
    return block('student-dashboard-layout', [
      block('student-dashboard-hero', [shape('eyebrow'), shape('hero-copy'), shape('hero-copy medium')]),
      block('student-availability-panel', [
        block('student-dashboard-toolbar', [
          block('student-dashboard-heading', [shape('section-title'), shape('section-copy')]),
          block('student-dashboard-controls', [
            block('student-dashboard-control', [shape('control-label'), shape('control-input')]),
            block('student-dashboard-control', [shape('control-label'), shape('control-input')]),
            block('student-dashboard-toggle', [shape('toggle-track'), shape('toggle-label')]),
            block('student-dashboard-control', [shape('control-label'), shape('control-input')])
          ])
        ]),
        block('student-faculty-grid', facultyCards)
      ])
    ]);
  }
  function studentRequestsPage() {
    const requests = Array.from({ length: 6 }, () => block('student-request-card', [
      block('student-request-top', [shape('request-status-badge'), shape('request-status-action')]),
      block('student-request-info', [
        block('student-request-faculty', [shape('request-avatar'), block('student-request-faculty-copy', [shape('faculty-label'), shape('faculty-name')])]),
        block('student-request-appointment', [shape('appointment-label'), shape('appointment-value')]),
        shape('request-type'),
        block('student-request-details', [shape('details-toggle')])
      ])
    ]));
    const summaries = Array.from({ length: 4 }, () => block('student-request-summary', [shape('summary-label'), shape('summary-value')]));
    return block('student-requests-layout', [
      block('student-requests-intro', [block('student-requests-intro-copy', [shape('eyebrow'), shape('requests-title'), shape('requests-description')]), shape('return-button')]),
      block('student-requests-panel', [
        block('student-requests-toolbar', [block('student-requests-heading', [shape('section-title'), shape('request-count')])]),
        block('student-request-summaries', summaries),
        block('student-request-filters', Array.from({ length: 5 }, () => shape('filter-button'))),
        block('student-requests-grid', requests)
      ])
    ]);
  }
  function skeleton(title, type, fullPage = false, studentPage = false) {
    const box = document.createElement('section');
    box.className = `faculty-skeleton faculty-skeleton-${type}`;
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    status.textContent = `Loading ${title}…`;
    box.append(status);
    const layout = fullPage && type === 'calendar' ? (studentPage ? studentSchedulePage() : schedulePage()) : fullPage && type === 'dashboard' ? dashboardPage() : fullPage && type === 'profile' ? profilePage() : fullPage && type === 'queue' ? queuePage() : fullPage && type === 'student-home' ? studentHomePage() : fullPage && type === 'student-dashboard' ? studentDashboardPage() : fullPage && type === 'student-requests' ? studentRequestsPage() : fullPage && type === 'student-profile' ? studentProfilePage() : fullPage && type === 'student-walkin' ? studentWalkInPage() : (() => {
      const shapes = document.createElement('div');
      shapes.className = 'faculty-skeleton-shapes';
      for (let i = 0; i < (type === 'calendar' ? 35 : 4); i++) {
        const placeholder = document.createElement('div');
        placeholder.className = 'faculty-skeleton-shape';
        shapes.append(placeholder);
      }
      return shapes;
    })();
    layout.setAttribute('aria-hidden', 'true');
    box.append(layout);
    if (studentPage || type.startsWith('student-')) box.classList.add('student-transition');
    return box;
  }
  window.facultyInitialLoading = window.pageInitialLoading = (region, title, type) => {
    if (!region) return () => {};
    const box = skeleton(title, type, false, Boolean(document.getElementById('student-navigation-destinations')));
    const children = Array.from(region.children);
    const saved = children.map(child => [child, child.style.visibility, child.inert]);
    saved.forEach(([child]) => { child.style.visibility = 'hidden'; child.inert = true; });
    region.classList.add('faculty-loading-region');
    region.setAttribute('aria-busy', 'true');
    region.append(box);
    return () => {
      box.remove();
      region.classList.remove('faculty-loading-region');
      region.removeAttribute('aria-busy');
      saved.forEach(([child, visibility, inert]) => { child.style.visibility = visibility; child.inert = inert; });
    };
  };
  document.addEventListener('DOMContentLoaded', () => {
    const config = document.getElementById('faculty-navigation-destinations') || document.getElementById('student-navigation-destinations');
    const main = document.querySelector('main');
    if (!config || !main) return;
    const destinations = JSON.parse(config.textContent);
    let overlay, timer, showTimer, previous;
    function reset() {
      clearTimeout(showTimer);
      showTimer = null;
      if (!overlay) return;
      overlay.remove(); overlay = null;
      clearTimeout(timer);
      main.style.visibility = previous.visibility;
      main.inert = previous.inert;
      document.documentElement.style.overflow = previous.rootOverflow;
      document.body.style.overflow = previous.bodyOverflow;
    }
    function position() {
      if (!overlay) return;
      const rect = main.getBoundingClientRect();
      const header = document.querySelector('.topbar')?.getBoundingClientRect();
      const top = Math.max(0, header?.bottom || 0, rect.top);
      // Cover the complete content viewport. A narrower skeleton left strips
      // exposed the previous page while navigation was in progress.
      const width = innerWidth;
      const left = 0;
      Object.assign(overlay.style, { left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${Math.max(0, innerHeight - top)}px` });
    }
    document.addEventListener('click', event => {
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const link = event.target.closest('a[href]');
      if (!link || link.hasAttribute('download') || (link.target && link.target !== '_self')) return;
      const url = new URL(link.href, location.href);
      if (url.origin !== location.origin || url.hash || url.href === location.href) return;
      const studentPage = Boolean(document.getElementById('student-navigation-destinations'));
      const destination = destinations[url.pathname] || (studentPage && /^\/student\/walk-ins\/[^/]+\/$/.test(url.pathname) ? ['Existing walk-in', 'student-walkin'] : null);
      if (!destination) return;
      reset();
      const [title, type] = destination;
      // Start the transition during the click event so the current page is
      // hidden before the browser paints another frame. Delaying this by a
      // timer briefly exposed the previous page behind the destination
      // skeleton on fast navigation.
      previous = { visibility: main.style.visibility, inert: main.inert };
      overlay = skeleton(title, type, true, studentPage);
      overlay.classList.add('faculty-transition');
      document.body.append(overlay);
      previous.rootOverflow = document.documentElement.style.overflow;
      previous.bodyOverflow = document.body.style.overflow;
      document.documentElement.style.overflow = 'hidden';
      document.body.style.overflow = 'hidden';
      main.style.visibility = 'hidden'; main.inert = true;
      position();
      timer = setTimeout(reset, 15000);
      queueMicrotask(() => { if (event.defaultPrevented) reset(); });
    });
    window.addEventListener('pageshow', reset);
    window.addEventListener('pagehide', reset);
    window.addEventListener('resize', position);
    window.addEventListener('scroll', position, { passive: true });
    window.addEventListener('keydown', event => { if (event.key === 'Escape') reset(); });
  });
})();
