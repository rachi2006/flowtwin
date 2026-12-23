/**
 * FlowTwin — Main JavaScript Module
 * Handles sidebar, modals, flash messages, and common UI interactions
 */

(function() {
  'use strict';

  // ============================================================
  // State
  // ============================================================
  const state = {
    sidebarOpen: false,
    charts: {},
  };

  // ============================================================
  // DOM Elements
  // ============================================================
  const elements = {
    sidebar: document.getElementById('sidebar'),
    sidebarToggle: document.getElementById('sidebarToggle'),
    sidebarOverlay: document.getElementById('sidebarOverlay'),
    mainContent: document.getElementById('mainContent'),
    flashContainer: document.getElementById('flashContainer'),
  };

  // ============================================================
  // Sidebar
  // ============================================================
  function initSidebar() {
    if (!elements.sidebarToggle || !elements.sidebar) return;

    elements.sidebarToggle.addEventListener('click', toggleSidebar);
    elements.sidebarOverlay?.addEventListener('click', closeSidebar);

    // Close sidebar on escape key
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && state.sidebarOpen) {
        closeSidebar();
      }
    });

    // Handle resize
    window.addEventListener('resize', () => {
      if (window.innerWidth >= 1024 && state.sidebarOpen) {
        closeSidebar();
      }
    });
  }

  function toggleSidebar() {
    state.sidebarOpen = !state.sidebarOpen;
    elements.sidebar.classList.toggle('open', state.sidebarOpen);
    elements.sidebarOverlay?.classList.toggle('visible', state.sidebarOpen);
    elements.sidebarToggle?.setAttribute('aria-expanded', state.sidebarOpen);
  }

  function closeSidebar() {
    state.sidebarOpen = false;
    elements.sidebar.classList.remove('open');
    elements.sidebarOverlay?.classList.remove('visible');
    elements.sidebarToggle?.setAttribute('aria-expanded', 'false');
  }

  // ============================================================
  // Flash Messages
  // ============================================================
  function initFlashMessages() {
    if (!elements.flashContainer) return;

    // Auto-dismiss after 5 seconds
    const flashes = elements.flashContainer.querySelectorAll('.flash');
    flashes.forEach(flash => {
      setTimeout(() => dismissFlash(flash), 5000);

      const closeBtn = flash.querySelector('.flash-close');
      if (closeBtn) {
        closeBtn.addEventListener('click', () => dismissFlash(flash));
      }
    });
  }

  function dismissFlash(flash) {
    flash.style.animation = 'slideIn 0.3s ease reverse';
    setTimeout(() => flash.remove(), 300);
  }

  // ============================================================
  // Modals
  // ============================================================
  function initModals() {
    // Close modal on overlay click
    document.addEventListener('click', (e) => {
      if (e.target.classList.contains('modal-overlay')) {
        closeModal(e.target);
      }
    });

    // Close modal on escape
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        const openModal = document.querySelector('.modal-overlay');
        if (openModal) closeModal(openModal);
      }
    });

    // Close buttons
    document.addEventListener('click', (e) => {
      if (e.target.classList.contains('modal-close') || e.target.closest('.modal-close')) {
        const modal = e.target.closest('.modal-overlay');
        if (modal) closeModal(modal);
      }
    });
  }

  function closeModal(overlay) {
    overlay.style.animation = 'fadeIn 0.2s ease reverse';
    setTimeout(() => overlay.remove(), 200);
  }

  function openModal(html) {
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.innerHTML = html;
    document.body.appendChild(overlay);

    // Focus first focusable element
    const focusable = overlay.querySelector('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
    if (focusable) focusable.focus();

    return overlay;
  }

  // ============================================================
  // Tables
  // ============================================================
  function initTables() {
    // Add sort functionality to tables with data-sortable
    document.querySelectorAll('table[data-sortable] th').forEach(th => {
      if (th.dataset.sort !== 'false') {
        th.style.cursor = 'pointer';
        th.tabIndex = 0;
        th.setAttribute('aria-sort', 'none');
        th.setAttribute('aria-label', `Sort by ${th.textContent.trim()}`);
        th.addEventListener('click', () => sortTable(th));
        th.addEventListener('keydown', (event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            sortTable(th);
          }
        });
      }
    });

    const makeOverflowTablesKeyboardAccessible = () => {
      document.querySelectorAll('.table-container').forEach(container => {
        const table = container.querySelector('table');
        if (!table) return;

        if (container.scrollWidth > container.clientWidth + 1) {
          const section = container.closest('section');
          const heading = section && section.querySelector('h2, h3');
          const label = heading ? heading.textContent.trim() : 'Data table';
          container.tabIndex = 0;
          container.setAttribute('role', 'region');
          container.setAttribute('aria-label', `${label}. Scroll horizontally to see all columns.`);
        } else if (container.getAttribute('role') === 'region') {
          container.removeAttribute('tabindex');
          container.removeAttribute('role');
          container.removeAttribute('aria-label');
        }
      });
    };

    makeOverflowTablesKeyboardAccessible();
    window.addEventListener('resize', makeOverflowTablesKeyboardAccessible);
    const tableObserver = new MutationObserver(makeOverflowTablesKeyboardAccessible);
    tableObserver.observe(document.body, { childList: true, subtree: true });
  }

  function sortTable(th) {
    const table = th.closest('table');
    const tbody = table.querySelector('tbody');
    const rows = Array.from(tbody.querySelectorAll('tr'));
    const index = Array.from(th.parentNode.children).indexOf(th);
    const isNumeric = th.dataset.type === 'numeric';
    const isDate = th.dataset.type === 'date';

    // Determine sort direction
    const currentDir = th.dataset.sortDir || 'none';
    const newDir = currentDir === 'asc' ? 'desc' : 'asc';

    // Update header indicators
    table.querySelectorAll('th').forEach(h => {
      h.dataset.sortDir = 'none';
      if (h.dataset.sort !== 'false') h.setAttribute('aria-sort', 'none');
      h.classList.remove('sort-asc', 'sort-desc');
    });
    th.dataset.sortDir = newDir;
    th.setAttribute('aria-sort', newDir === 'asc' ? 'ascending' : 'descending');
    th.classList.add(newDir === 'asc' ? 'sort-asc' : 'sort-desc');

    // Sort rows
    rows.sort((a, b) => {
      const aCell = a.children[index];
      const bCell = b.children[index];
      const aVal = aCell?.dataset.sortValue || aCell?.textContent.trim() || '';
      const bVal = bCell?.dataset.sortValue || bCell?.textContent.trim() || '';

      let comparison = 0;
      if (isNumeric || isDate) {
        const numericValue = value => {
          const normalized = isNumeric ? value.replace(/[^\d.+-]/g, '') : value;
          const parsed = isDate
            ? Date.parse(normalized)
            : normalized ? Number(normalized) : NaN;
          return Number.isFinite(parsed) ? parsed : null;
        };
        const aNumber = numericValue(aVal);
        const bNumber = numericValue(bVal);
        if (aNumber === null || bNumber === null) {
          return aNumber === bNumber ? 0 : aNumber === null ? 1 : -1;
        } else {
          comparison = aNumber - bNumber;
        }
      } else {
        comparison = aVal.localeCompare(bVal);
      }

      return newDir === 'asc' ? comparison : -comparison;
    });

    // Re-append sorted rows
    rows.forEach(row => tbody.appendChild(row));
  }

  // ============================================================
  // Forms
  // ============================================================
  function initForms() {
    const submittedForms = new WeakSet();
    document.addEventListener('submit', (event) => {
      const form = event.target;
      if (
        event.defaultPrevented ||
        !(form instanceof HTMLFormElement) ||
        form.method.toUpperCase() !== 'POST' ||
        form.dataset.allowRepeat === 'true'
      ) return;

      if (submittedForms.has(form)) {
        event.preventDefault();
        return;
      }

      submittedForms.add(form);
      form.setAttribute('aria-busy', 'true');
      form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach(button => {
        button.disabled = true;
        const loadingText = button.dataset.loadingText || 'Submitting...';
        if (button instanceof HTMLInputElement) {
          button.dataset.originalValue = button.value;
          button.value = loadingText;
        } else {
          button.dataset.originalHtml = button.innerHTML;
          button.textContent = loadingText;
        }
      });
    });

    window.addEventListener('pageshow', () => {
      document.querySelectorAll('form[aria-busy="true"]').forEach(form => {
        form.removeAttribute('aria-busy');
        form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach(button => {
          button.disabled = false;
          if (button instanceof HTMLInputElement && button.dataset.originalValue) {
            button.value = button.dataset.originalValue;
            delete button.dataset.originalValue;
          } else if (button.dataset.originalHtml) {
            button.innerHTML = button.dataset.originalHtml;
            delete button.dataset.originalHtml;
          }
        });
      });
    });

    // Auto-submit on enter for search inputs
    document.querySelectorAll('input[data-auto-submit]').forEach(input => {
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          const form = input.closest('form');
          if (form) form.submit();
        }
      });
    });

    // Confirm destructive actions
    document.querySelectorAll('[data-confirm]').forEach(el => {
      el.addEventListener('click', (e) => {
        const message = el.dataset.confirm;
        if (!confirm(message)) {
          e.preventDefault();
        }
      });
    });
  }

  // ============================================================
  // Charts (Chart.js helpers)
  // ============================================================
  const chartDefaults = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        display: true,
        position: 'top',
        labels: {
          color: '#536158',
          font: { family: 'Inter', size: 11 },
          padding: 16,
          usePointStyle: true,
        },
      },
      tooltip: {
        backgroundColor: '#17241b',
        titleColor: '#ffffff',
        bodyColor: '#dce6df',
        borderColor: '#d7dfd9',
        borderWidth: 1,
        padding: 12,
        cornerRadius: 8,
        displayColors: true,
      },
    },
    scales: {
      x: {
        grid: { color: '#e5eae6', drawBorder: false },
        ticks: { color: '#5d6b62', font: { family: 'Inter', size: 11 } },
      },
      y: {
        grid: { color: '#e5eae6', drawBorder: false },
      ticks: { color: '#5d6b62', font: { family: 'Inter', size: 11 } },
      },
    },
    interaction: {
      intersect: false,
      mode: 'index',
    },
  };

  function createChart(canvasId, config) {
    const ctx = document.getElementById(canvasId);
    if (!ctx) return null;

    // Destroy existing chart
    if (state.charts[canvasId]) {
      state.charts[canvasId].destroy();
    }

    const mergedConfig = deepMerge(chartDefaults, config);
    const chart = new Chart(ctx, mergedConfig);
    state.charts[canvasId] = chart;
    return chart;
  }

  function destroyChart(canvasId) {
    if (state.charts[canvasId]) {
      state.charts[canvasId].destroy();
      delete state.charts[canvasId];
    }
  }

  function destroyAllCharts() {
    Object.keys(state.charts).forEach(destroyChart);
  }

  function deepMerge(target, source) {
    const result = { ...target };
    for (const key of Object.keys(source)) {
      if (source[key] && typeof source[key] === 'object' && !Array.isArray(source[key])) {
        result[key] = deepMerge(target[key] || {}, source[key]);
      } else {
        result[key] = source[key];
      }
    }
    return result;
  }

  // ============================================================
  // API Helpers
  // ============================================================
  async function apiGet(url) {
    const response = await fetch(url, {
      headers: { 'Accept': 'application/json' },
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  async function apiPost(url, data) {
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'X-CSRFToken': csrfToken || '',
      },
      body: JSON.stringify(data),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  // ============================================================
  // Utility Functions
  // ============================================================
  function formatCurrency(value, symbol = '₹') {
    if (value == null) return `${symbol}0.00`;
    return `${symbol}${Number(value).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function formatNumber(value) {
    if (value == null) return '0';
    return Number(value).toLocaleString('en-US');
  }

  function formatPercent(value) {
    if (value == null) return '0%';
    return `${(Number(value) * 100).toFixed(1)}%`;
  }

  function formatDate(date) {
    if (!date) return '';
    const value = typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date)
      ? `${date}T00:00:00`
      : date;
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  }

  function debounce(fn, delay) {
    let timeoutId;
    return (...args) => {
      clearTimeout(timeoutId);
      timeoutId = setTimeout(() => fn(...args), delay);
    };
  }

  function throttle(fn, limit) {
    let inThrottle;
    return (...args) => {
      if (!inThrottle) {
        fn(...args);
        inThrottle = true;
        setTimeout(() => inThrottle = false, limit);
      }
    };
  }

  // ============================================================
  // Export Public API
  // ============================================================
  window.FlowTwin = {
    state,
    elements,
    initSidebar,
    toggleSidebar,
    closeSidebar,
    initFlashMessages,
    initModals,
    openModal,
    closeModal,
    initTables,
    initForms,
    createChart,
    destroyChart,
    destroyAllCharts,
    apiGet,
    apiPost,
    formatCurrency,
    formatNumber,
    formatPercent,
    formatDate,
    debounce,
    throttle,
  };

  // ============================================================
  // Auto-initialize on DOM ready
  // ============================================================
  document.addEventListener('DOMContentLoaded', () => {
    initSidebar();
    initFlashMessages();
    initModals();
    initTables();
    initForms();
  });

  // Handle page navigation (for SPA-like behavior if needed)
  window.addEventListener('beforeunload', () => {
    destroyAllCharts();
  });

})();