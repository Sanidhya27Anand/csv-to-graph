/* ============================================================================
   HEALTHCARE BILLING INTELLIGENCE PLATFORM - SHARED JS
   API helpers, utilities, and common functions
   ============================================================================ */

// API base URL (update this if your Flask server runs on a different port)
const API_BASE = 'http://localhost:5000';

// Make API_BASE globally accessible
window.API_BASE = API_BASE;

// ============================================================================
// API HELPERS
// ============================================================================

/**
 * Make API request with error handling
 */
async function apiRequest(endpoint, options = {}) {
  try {
    const response = await fetch(`${API_BASE}${endpoint}`, {
      headers: {
        'Content-Type': 'application/json',
        ...options.headers,
      },
      ...options,
    });

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.error || `HTTP ${response.status}`);
    }

    return data;
  } catch (error) {
    console.error(`API Error [${endpoint}]:`, error);
    throw error;
  }
}

/**
 * Upload CSV file
 */
async function uploadCSV(file) {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(`${API_BASE}/api/csv/upload`, {
    method: 'POST',
    body: formData,
  });

  return response.json();
}

/**
 * Generate schema from uploaded CSV
 */
async function generateSchema(analysis) {
  return apiRequest('/api/csv/generate-schema', {
    method: 'POST',
    body: JSON.stringify({ analysis }),
  });
}

/**
 * Execute approved schema
 */
async function executeSchema(approved = true, dryRun = false) {
  return apiRequest('/api/csv/create-schema', {
    method: 'POST',
    body: JSON.stringify({ approved, dryRun }),
  });
}

/**
 * Get Neo4j schema
 */
async function getSchema() {
  return apiRequest('/api/schema');
}

/**
 * Get dashboard stats
 */
async function getDashboardStats() {
  return apiRequest('/api/stats');
}

/**
 * Get all synonyms
 */
async function getSynonyms() {
  return apiRequest('/api/synonyms');
}

/**
 * Add/update synonym
 */
async function saveSynonym(synonymData) {
  return apiRequest('/api/synonyms', {
    method: 'POST',
    body: JSON.stringify(synonymData),
  });
}

/**
 * Delete synonym
 */
async function deleteSynonym(synonym) {
  return apiRequest('/api/synonyms', {
    method: 'DELETE',
    body: JSON.stringify({ synonym }),
  });
}

/**
 * Get TTL versions
 */
async function getTTLVersions() {
  return apiRequest('/api/ttl/versions');
}

/**
 * Switch TTL version
 */
async function switchTTLVersion(version) {
  return apiRequest('/api/ttl/versions/switch', {
    method: 'POST',
    body: JSON.stringify({ version }),
  });
}

/**
 * Execute Neo4j query (read-only)
 */
async function executeQuery(cypher) {
  return apiRequest('/api/neo4j/query', {
    method: 'POST',
    body: JSON.stringify({ query: cypher }),
  });
}

/**
 * Generate Cypher from natural language
 */
async function generateCypher(question) {
  return apiRequest('/api/compare', {
    method: 'POST',
    body: JSON.stringify({ question }),
  });
}

/**
 * Get ontology data
 */
async function getOntology() {
  return apiRequest('/api/ontology');
}

/**
 * Get TTL file content
 */
async function getTTLContent() {
  return apiRequest('/api/ttl');
}

// ============================================================================
// UI HELPERS
// ============================================================================

/**
 * Show loading overlay
 */
function showLoading(message = 'Loading...') {
  const overlay = document.createElement('div');
  overlay.className = 'loading-overlay';
  overlay.id = 'loadingOverlay';
  overlay.innerHTML = `
    <div class="loading-content">
      <div class="loading-spinner"></div>
      <div class="loading-text">${message}</div>
    </div>
  `;
  document.body.appendChild(overlay);
}

/**
 * Hide loading overlay
 */
function hideLoading() {
  const overlay = document.getElementById('loadingOverlay');
  if (overlay) {
    overlay.remove();
  }
}

/**
 * Show alert message
 */
function showAlert(message, type = 'info', containerId = 'alertContainer') {
  const container = document.getElementById(containerId);
  if (!container) return;

  const alert = document.createElement('div');
  alert.className = `alert alert-${type}`;
  alert.textContent = message;

  container.innerHTML = '';
  container.appendChild(alert);

  // Auto-remove after 5 seconds for success messages
  if (type === 'success') {
    setTimeout(() => alert.remove(), 5000);
  }
}

/**
 * Format number with commas
 */
function formatNumber(num) {
  return num.toLocaleString();
}

/**
 * Format timestamp
 */
function formatTimestamp(isoString) {
  if (!isoString) return 'N/A';
  const date = new Date(isoString);
  return date.toLocaleString();
}

/**
 * Escape HTML to prevent XSS
 */
function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

/**
 * Copy text to clipboard
 */
async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (err) {
    console.error('Copy failed:', err);
    return false;
  }
}

/**
 * Download text as file
 */
function downloadFile(content, filename, type = 'text/plain') {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

/**
 * Render JSON as pretty formatted code
 */
function renderJSON(data, containerId) {
  const container = document.getElementById(containerId);
  if (!container) return;

  container.innerHTML = `<pre>${JSON.stringify(data, null, 2)}</pre>`;
}

/**
 * Render table from array of objects
 */
function renderTable(data, containerId, columns = null) {
  const container = document.getElementById(containerId);
  if (!container || !data || data.length === 0) {
    container.innerHTML = '<p class="text-muted">No data available</p>';
    return;
  }

  // Use provided columns or extract from first row
  const cols = columns || Object.keys(data[0]);

  let html = `
    <div class="table-wrapper">
      <table class="data-table">
        <thead>
          <tr>
            ${cols.map(col => `<th>${escapeHtml(col)}</th>`).join('')}
          </tr>
        </thead>
        <tbody>
  `;

  data.forEach(row => {
    html += '<tr>';
    cols.forEach(col => {
      const value = row[col];
      const displayValue = value === null || value === undefined ? '' : 
                          typeof value === 'object' ? JSON.stringify(value) : 
                          String(value);
      html += `<td>${escapeHtml(displayValue)}</td>`;
    });
    html += '</tr>';
  });

  html += `
        </tbody>
      </table>
    </div>
  `;

  container.innerHTML = html;
}

/**
 * File upload handler with drag & drop
 */
function setupFileUpload(uploadAreaId, inputId, onFileSelected) {
  const uploadArea = document.getElementById(uploadAreaId);
  const fileInput = document.getElementById(inputId);

  if (!uploadArea || !fileInput) return;

  // Click to upload
  uploadArea.addEventListener('click', () => fileInput.click());

  // File selected via input
  fileInput.addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (file) onFileSelected(file);
  });

  // Drag & drop
  uploadArea.addEventListener('dragover', (e) => {
    e.preventDefault();
    uploadArea.classList.add('drag-over');
  });

  uploadArea.addEventListener('dragleave', () => {
    uploadArea.classList.remove('drag-over');
  });

  uploadArea.addEventListener('drop', (e) => {
    e.preventDefault();
    uploadArea.classList.remove('drag-over');
    const file = e.dataTransfer.files[0];
    if (file) onFileSelected(file);
  });
}

/**
 * Update progress step UI
 */
function updateProgressStep(stepNumber) {
  const steps = document.querySelectorAll('.progress-step');
  steps.forEach((step, index) => {
    const circle = step.querySelector('.step-circle');
    if (index + 1 < stepNumber) {
      circle.classList.add('completed');
      circle.classList.remove('active');
    } else if (index + 1 === stepNumber) {
      circle.classList.add('active');
      circle.classList.remove('completed');
    } else {
      circle.classList.remove('active', 'completed');
    }
  });
}

/**
 * Format Cypher query with basic syntax highlighting
 */
function formatCypher(cypher) {
  // Simple keyword highlighting
  const keywords = ['MATCH', 'WHERE', 'RETURN', 'WITH', 'ORDER BY', 'LIMIT', 'SKIP', 
                   'CREATE', 'MERGE', 'DELETE', 'SET', 'REMOVE', 'UNWIND', 'CALL'];
  
  let formatted = cypher;
  keywords.forEach(keyword => {
    const regex = new RegExp(`\\b${keyword}\\b`, 'gi');
    formatted = formatted.replace(regex, `<span style="color: var(--accent-primary); font-weight: 600;">${keyword}</span>`);
  });

  return formatted;
}

// ============================================================================
// VALIDATION HELPERS
// ============================================================================

/**
 * Validate CSV file
 */
function validateCSVFile(file) {
  const maxSize = 50 * 1024 * 1024; // 50MB
  const validExtensions = ['.csv', '.txt'];

  if (file.size > maxSize) {
    return { valid: false, error: 'File size exceeds 50MB limit' };
  }

  const ext = file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
  if (!validExtensions.includes(ext)) {
    return { valid: false, error: 'Only CSV files are allowed' };
  }

  return { valid: true };
}

/**
 * Validate Cypher query (basic client-side check)
 */
function validateCypher(cypher) {
  const forbidden = ['CREATE', 'DELETE', 'SET', 'MERGE', 'REMOVE', 'DROP', 'DETACH'];
  const cypherUpper = cypher.toUpperCase();

  for (const keyword of forbidden) {
    if (cypherUpper.includes(keyword)) {
      return { valid: false, error: `Write operation detected: ${keyword}` };
    }
  }

  if (!cypher.trim()) {
    return { valid: false, error: 'Query cannot be empty' };
  }

  return { valid: true };
}

// ============================================================================
// EXPORT
// ============================================================================

// Make functions globally available
window.API = {
  uploadCSV,
  generateSchema,
  executeSchema,
  getSchema,
  getDashboardStats,
  getSynonyms,
  saveSynonym,
  deleteSynonym,
  getTTLVersions,
  switchTTLVersion,
  executeQuery,
  generateCypher,
  getOntology,
  getTTLContent,
};

window.UI = {
  showLoading,
  hideLoading,
  showAlert,
  formatNumber,
  formatTimestamp,
  escapeHtml,
  copyToClipboard,
  downloadFile,
  renderJSON,
  renderTable,
  setupFileUpload,
  updateProgressStep,
  formatCypher,
  validateCSVFile,
  validateCypher,
};
