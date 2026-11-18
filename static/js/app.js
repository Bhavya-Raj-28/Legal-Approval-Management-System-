/**
 * Legal Approval Management System - Main Enterprise Application
 * Inspired by ServiceNow Legal Service Delivery & Meon RERA Compliance Software
 * Built for the Legal Department of Pride Infrastructure & Developers
 */

const { useState, useEffect, useMemo, useRef } = React;

// ============================================================================
// 1. SVG ICONS COMPONENT (Crisp, Self-Contained, Zero External Dependency)
// ============================================================================
function Icon({ name, className = "w-4 h-4", ...props }) {
  const icons = {
    dashboard: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" />
      </svg>
    ),
    projects: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4" />
      </svg>
    ),
    approvals: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    userCheck: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
      </svg>
    ),
    documents: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
      </svg>
    ),
    deadlines: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
      </svg>
    ),
    reports: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
      </svg>
    ),
    settings: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
      </svg>
    ),
    bell: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
      </svg>
    ),
    search: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
      </svg>
    ),
    plus: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
      </svg>
    ),
    filter: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2.586a1 1 0 01-.293.707l-6.414 6.414a1 1 0 00-.293.707V17l-4 4v-6.586a1 1 0 00-.293-.707L3.293 7.293A1 1 0 013 6.586V4z" />
      </svg>
    ),
    download: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
      </svg>
    ),
    eye: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
      </svg>
    ),
    checkCircle: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    xCircle: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    alertTriangle: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
      </svg>
    ),
    clock: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    chevronRight: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
      </svg>
    ),
    chevronDown: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
      </svg>
    ),
    refreshCw: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
      </svg>
    ),
    paperclip: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15.172 7l-6.586 6.586a2 2 0 102.828 2.828l6.414-6.586a4 4 0 00-5.656-5.656l-6.415 6.585a6 6 0 108.486 8.486L20.5 13" />
      </svg>
    ),
    shield: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
      </svg>
    ),
    arrowRight: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14 5l7 7m0 0l-7 7m7-7H3" />
      </svg>
    ),
    edit: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
      </svg>
    ),
    externalLink: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
      </svg>
    )
  };

  return icons[name] || icons.dashboard;
}

// ============================================================================
// 2. STATUS BADGE COMPONENT
// ============================================================================
function StatusBadge({ status, className = "" }) {
  const configs = {
    'Draft': { bg: 'bg-slate-100 text-slate-700 border-slate-300', dot: 'bg-slate-400' },
    'Documents Pending': { bg: 'bg-amber-50 text-amber-800 border-amber-300', dot: 'bg-amber-500' },
    'Ready for Submission': { bg: 'bg-indigo-50 text-indigo-800 border-indigo-300', dot: 'bg-indigo-500' },
    'Submitted': { bg: 'bg-blue-50 text-blue-800 border-blue-300', dot: 'bg-blue-500' },
    'Under Review': { bg: 'bg-purple-50 text-purple-800 border-purple-300', dot: 'bg-purple-500' },
    'Clarification Required': { bg: 'bg-orange-50 text-orange-800 border-orange-300', dot: 'bg-orange-600' },
    'Approved': { bg: 'bg-emerald-50 text-emerald-800 border-emerald-300', dot: 'bg-emerald-600' },
    'Rejected': { bg: 'bg-rose-50 text-rose-800 border-rose-300', dot: 'bg-rose-600' },
    'Expired': { bg: 'bg-zinc-100 text-zinc-800 border-zinc-400', dot: 'bg-zinc-500' }
  };

  const c = configs[status] || { bg: 'bg-slate-100 text-slate-700 border-slate-300', dot: 'bg-slate-400' };

  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${c.bg} ${className}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${c.dot}`}></span>
      {status}
    </span>
  );
}

// Priority Badge
function PriorityBadge({ priority }) {
  const map = {
    'Critical': 'bg-rose-100 text-rose-800 border-rose-200',
    'High': 'bg-orange-100 text-orange-800 border-orange-200',
    'Medium': 'bg-amber-100 text-amber-800 border-amber-200',
    'Low': 'bg-slate-100 text-slate-700 border-slate-200'
  };
  return (
    <span className={`px-2 py-0.5 rounded text-[11px] font-semibold border ${map[priority] || map.Medium}`}>
      {priority}
    </span>
  );
}

// ============================================================================
// 3. SERVICE-NOW STYLE CHEVRON PIPELINE TRACKER
// ============================================================================
function ChevronPipelineTracker({ currentStatus }) {
  const stages = [
    { key: 'Draft', label: '1. Draft' },
    { key: 'Documents Pending', label: '2. Docs Pending' },
    { key: 'Ready for Submission', label: '3. Ready' },
    { key: 'Submitted', label: '4. Submitted' },
    { key: 'Under Review', label: '5. Under Review' },
    { key: 'Clarification Required', label: '6. Clarification' },
    { key: 'Approved', label: '7. Approved' }
  ];

  const getStageIndex = (st) => {
    if (st === 'Rejected') return 6;
    if (st === 'Expired') return 6;
    return stages.findIndex(s => s.key === st);
  };

  const currentIndex = getStageIndex(currentStatus);

  return (
    <div className="w-full overflow-x-auto py-2">
      <div className="flex items-center min-w-[700px]">
        {stages.map((stage, idx) => {
          let statusClass = "bg-slate-100 text-slate-500 border border-slate-200";
          if (idx < currentIndex) {
            statusClass = "bg-slate-200 text-slate-800 font-semibold";
          } else if (idx === currentIndex) {
            if (currentStatus === 'Clarification Required') {
              statusClass = "bg-orange-500 text-white font-bold ring-2 ring-orange-200";
            } else if (currentStatus === 'Approved') {
              statusClass = "bg-emerald-600 text-white font-bold ring-2 ring-emerald-200";
            } else {
              statusClass = "bg-navy-800 text-white font-bold ring-2 ring-navy-200";
            }
          }

          return (
            <div
              key={stage.key}
              className={`pipeline-step flex-1 text-center py-2 px-3 text-xs tracking-tight ${statusClass}`}
            >
              <div className="truncate">{stage.label}</div>
            </div>
          );
        })}
      </div>
      {currentStatus === 'Rejected' && (
        <div className="mt-2 text-xs font-semibold text-rose-600 flex items-center gap-1.5 bg-rose-50 p-2 rounded border border-rose-200">
          <Icon name="xCircle" className="w-4 h-4" />
          <span>Workflow Halted: Application Rejected by Authority. Shortfall reply or fresh revision required.</span>
        </div>
      )}
      {currentStatus === 'Expired' && (
        <div className="mt-2 text-xs font-semibold text-zinc-700 flex items-center gap-1.5 bg-zinc-100 p-2 rounded border border-zinc-300">
          <Icon name="clock" className="w-4 h-4" />
          <span>Statutory Validity Period Has Lapsed. Renewal Application Required Immediately.</span>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 4. MAIN APPLICATION ROOT COMPONENT
// ============================================================================
function App() {
  // Navigation & View state
  const [activeTab, setActiveTab] = useState('overview');
  const [globalSearch, setGlobalSearch] = useState('');
  const [selectedProjectId, setSelectedProjectId] = useState(null);
  const [selectedApprovalId, setSelectedApprovalId] = useState(null);
  
  // Data state
  const [stats, setStats] = useState(null);
  const [projects, setProjects] = useState([]);
  const [approvals, setApprovals] = useState([]);
  const [authorities, setAuthorities] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [deadlines, setDeadlines] = useState(null);
  const [reportsData, setReportsData] = useState(null);
  const [users, setUsers] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);

  // User Persona State (Role-based access)
  const personas = [
    { id: 1, name: 'Vikramaditya Sharma', role: 'Admin', title: 'Chief Legal Officer', avatar: 'VS', badge: 'Admin - Full Access' },
    { id: 2, name: 'Pooja Nambiar', role: 'Legal Manager', title: 'Manager - Regulatory Affairs', avatar: 'PN', badge: 'Legal Manager' },
    { id: 3, name: 'Kiran Kumar Reddy', role: 'Legal Executive', title: 'Executive - Statutory Liaison', avatar: 'KR', badge: 'Legal Executive' },
    { id: 4, name: 'Sneha Ananth', role: 'Legal Executive', title: 'Executive - RERA & Environment', avatar: 'SA', badge: 'Legal Executive' },
    { id: 5, name: 'Sanjay Singhania', role: 'Management', title: 'Managing Director', avatar: 'SS', badge: 'Management (Read Only)' }
  ];
  const [currentUser, setCurrentUser] = useState(personas[0]);
  const [isPersonaMenuOpen, setIsPersonaMenuOpen] = useState(false);
  const [isNotifOpen, setIsNotifOpen] = useState(false);

  // Modals state
  const [isNewProjectModalOpen, setIsNewProjectModalOpen] = useState(false);
  const [isNewApprovalModalOpen, setIsNewApprovalModalOpen] = useState(false);
  const [isStatusModalOpen, setIsStatusModalOpen] = useState(false);
  const [isAssignModalOpen, setIsAssignModalOpen] = useState(false);
  const [isUploadDocModalOpen, setIsUploadDocModalOpen] = useState(false);
  const [isVerifiedDeadlineModalOpen, setIsVerifiedDeadlineModalOpen] = useState(false);
  const [previewDocId, setPreviewDocId] = useState(null);
  const [activeApprovalForModal, setActiveApprovalForModal] = useState(null);

  // Toast state
  const [toast, setToast] = useState(null);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  // Fetch all core data
  const fetchData = async () => {
    try {
      const [statsRes, projRes, appRes, authRes, docRes, dlRes, notifRes, usersRes] = await Promise.all([
        fetch('/api/stats').then(r => r.json()),
        fetch('/api/projects').then(r => r.json()),
        fetch('/api/approvals').then(r => r.json()),
        fetch('/api/authorities').then(r => r.json()),
        fetch('/api/documents').then(r => r.json()),
        fetch('/api/deadlines').then(r => r.json()),
        fetch('/api/notifications').then(r => r.json()),
        fetch('/api/users').then(r => r.json())
      ]);

      setStats(statsRes);
      setProjects(projRes);
      setApprovals(appRes);
      setAuthorities(authRes);
      setDocuments(docRes);
      setDeadlines(dlRes);
      setNotifications(notifRes.notifications || []);
      setUnreadCount(notifRes.unread_count || 0);
      setUsers(usersRes);
    } catch (err) {
      console.error("Error fetching data:", err);
      showToast("Error synchronizing data with server", "error");
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  // Quick Switch Project Detail
  const openProjectProfile = (projectId) => {
    setSelectedProjectId(projectId);
    setActiveTab('project-profile');
  };

  // Quick Open Approval Detail
  const openApprovalDetail = (approvalId) => {
    setSelectedApprovalId(approvalId);
  };

  return (
    <div className="flex h-screen overflow-hidden bg-slate-50 text-slate-800">
      
      {/* Toast Notification Container */}
      {toast && (
        <div className="fixed top-4 right-4 z-50 flex items-center gap-2 px-4 py-3 rounded-lg shadow-lg text-sm font-medium transition-all duration-300 animate-slide-in bg-navy-900 text-white border border-navy-700">
          <Icon name={toast.type === 'error' ? 'alertTriangle' : 'checkCircle'} className={`w-5 h-5 ${toast.type === 'error' ? 'text-rose-400' : 'text-emerald-400'}`} />
          <span>{toast.message}</span>
        </div>
      )}

      {/* ======================================================================
          SIDEBAR NAVIGATION
      ====================================================================== */}
      <aside className="w-64 bg-navy-900 text-white flex flex-col flex-shrink-0 z-30 border-r border-navy-800 shadow-xl">
        {/* Brand Header */}
        <div className="h-16 px-5 flex items-center gap-3 border-b border-navy-800 bg-navy-900">
          <div className="w-9 h-9 rounded-lg bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center font-black text-white text-base shadow-md">
            P
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white flex items-center gap-1.5">
              <span>PRIDE INFRA</span>
              <span className="text-[10px] bg-blue-500/20 text-blue-300 px-1.5 py-0.5 rounded font-mono">LEGAL</span>
            </div>
            <div className="text-[11px] text-slate-400 truncate">Statutory Clearances</div>
          </div>
        </div>

        {/* Navigation Items */}
        <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
          <div className="text-[10px] font-bold text-slate-400 tracking-wider uppercase px-3 mb-2">Modules</div>

          {[
            { id: 'overview', label: 'Overview', icon: 'dashboard', badge: null },
            { id: 'projects', label: 'Projects', icon: 'projects', badge: projects.length },
            { id: 'all-approvals', label: 'All Approvals', icon: 'approvals', badge: approvals.length },
            { id: 'my-approvals', label: 'My Assigned', icon: 'userCheck', badge: approvals.filter(a => a.assigned_to_id === currentUser.id && !['Approved', 'Rejected'].includes(a.current_status)).length },
            { id: 'documents', label: 'Document Repository', icon: 'documents', badge: documents.length },
            { id: 'deadlines', label: 'Deadlines & Renewals', icon: 'deadlines', badge: stats?.kpis?.overdue_approvals > 0 ? `${stats.kpis.overdue_approvals} Overdue` : null, badgeClass: 'bg-rose-500 text-white font-bold' },
            { id: 'reports', label: 'Reports & Export', icon: 'reports', badge: 'CSV' },
            { id: 'users-settings', label: 'Users & Settings', icon: 'settings', badge: null }
          ].map(item => {
            const isActive = activeTab === item.id || (activeTab === 'project-profile' && item.id === 'projects');
            return (
              <button
                key={item.id}
                onClick={() => {
                  setActiveTab(item.id);
                  if (item.id === 'projects') setSelectedProjectId(null);
                }}
                className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-navy-700 text-white shadow-sm border border-navy-600'
                    : 'text-slate-300 hover:bg-navy-800/80 hover:text-white'
                }`}
              >
                <div className="flex items-center gap-3">
                  <Icon name={item.icon} className={`w-4 h-4 ${isActive ? 'text-blue-400' : 'text-slate-400'}`} />
                  <span>{item.label}</span>
                </div>
                {item.badge !== null && item.badge !== 0 && (
                  <span className={`text-[11px] px-2 py-0.5 rounded-full ${item.badgeClass || 'bg-navy-800 text-slate-300 border border-navy-700'}`}>
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Database & System Status Card */}
        <div className="p-3 m-3 rounded-lg bg-navy-800/60 border border-navy-700/60 text-xs">
          <div className="flex items-center justify-between text-slate-300 mb-1">
            <span className="font-semibold text-[11px] text-slate-200">System Connected</span>
            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
          </div>
          <div className="text-[11px] text-slate-400 leading-tight">SQLite Transactional Engine</div>
          <div className="text-[10px] text-slate-500 mt-1 font-mono">Date: 18-Nov-2026 (IST)</div>
        </div>

        {/* Current User Persona Footer */}
        <div className="p-3 border-t border-navy-800 bg-navy-950 flex items-center justify-between">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-full bg-blue-600 text-white font-bold flex items-center justify-center text-xs flex-shrink-0">
              {currentUser.avatar}
            </div>
            <div className="min-w-0">
              <div className="text-xs font-semibold text-white truncate">{currentUser.name}</div>
              <div className="text-[10px] text-blue-300 truncate">{currentUser.role}</div>
            </div>
          </div>
        </div>
      </aside>

      {/* ======================================================================
          MAIN CONTENT AREA
      ====================================================================== */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        
        {/* TOP NAVBAR */}
        <header className="h-16 bg-white border-b border-slate-200 px-6 flex items-center justify-between flex-shrink-0 z-20">
          {/* Left: Breadcrumbs & Global Search */}
          <div className="flex items-center gap-6 flex-1 max-w-2xl">
            <div className="flex items-center gap-2 text-sm text-slate-600">
              <span className="font-semibold text-navy-800">Legal Department</span>
              <span className="text-slate-300">/</span>
              <span className="capitalize font-medium text-slate-800">{activeTab.replace('-', ' ')}</span>
            </div>

            {/* Global Search Bar */}
            <div className="relative flex-1">
              <Icon name="search" className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search projects, approval reference numbers, authorities, documents..."
                value={globalSearch}
                onChange={(e) => setGlobalSearch(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && globalSearch.trim()) {
                    setActiveTab('all-approvals');
                  }
                }}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg pl-9 pr-4 py-1.5 text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-navy-700 focus:bg-white transition"
              />
            </div>
          </div>

          {/* Right: Actions, Notifications & User Switcher */}
          <div className="flex items-center gap-3">
            {/* Quick Action Buttons */}
            {currentUser.role !== 'Management' && (
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setIsNewApprovalModalOpen(true)}
                  className="flex items-center gap-1.5 px-3 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded-lg text-xs font-semibold shadow-sm transition"
                >
                  <Icon name="plus" className="w-3.5 h-3.5" />
                  <span>New Approval</span>
                </button>
                <button
                  onClick={() => setIsUploadDocModalOpen(true)}
                  className="flex items-center gap-1.5 px-3 py-1.5 bg-white hover:bg-slate-50 border border-slate-300 text-slate-700 rounded-lg text-xs font-medium transition"
                >
                  <Icon name="paperclip" className="w-3.5 h-3.5" />
                  <span>Upload Doc</span>
                </button>
              </div>
            )}

            {/* Notification Bell */}
            <div className="relative">
              <button
                onClick={() => setIsNotifOpen(!isNotifOpen)}
                className="relative p-2 rounded-lg text-slate-600 hover:bg-slate-100 transition"
                title="Statutory Notifications & Deadline Alerts"
              >
                <Icon name="bell" className="w-5 h-5" />
                {unreadCount > 0 && (
                  <span className="absolute top-1 right-1 w-4 h-4 bg-rose-600 text-white rounded-full text-[10px] font-bold flex items-center justify-center animate-pulse">
                    {unreadCount}
                  </span>
                )}
              </button>

              {/* Notification Dropdown Drawer */}
              {isNotifOpen && (
                <div className="absolute right-0 mt-2 w-96 bg-white rounded-xl shadow-2xl border border-slate-200 z-50 overflow-hidden animate-in fade-in slide-in-from-top-2">
                  <div className="p-3.5 bg-navy-900 text-white flex items-center justify-between">
                    <div>
                      <div className="text-xs font-bold uppercase tracking-wider text-slate-300">Statutory Alerts & Actions</div>
                      <div className="text-[11px] text-slate-400">{unreadCount} Unread Notifications</div>
                    </div>
                    {unreadCount > 0 && (
                      <button
                        onClick={async () => {
                          await fetch('/api/notifications/mark-all-read', { method: 'POST' });
                          fetchData();
                        }}
                        className="text-[11px] text-blue-300 hover:text-white underline"
                      >
                        Mark All Read
                      </button>
                    )}
                  </div>
                  <div className="max-h-80 overflow-y-auto divide-y divide-slate-100">
                    {notifications.length === 0 ? (
                      <div className="p-4 text-center text-xs text-slate-400">No active notifications</div>
                    ) : (
                      notifications.map(n => (
                        <div
                          key={n.id}
                          onClick={() => {
                            if (n.approval_id) openApprovalDetail(n.approval_id);
                            setIsNotifOpen(false);
                          }}
                          className={`p-3 text-xs hover:bg-slate-50 cursor-pointer transition ${n.is_read ? 'opacity-60' : 'bg-blue-50/40'}`}
                        >
                          <div className="flex items-center justify-between mb-1">
                            <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                              n.type === 'URGENT' ? 'bg-rose-100 text-rose-800' :
                              n.type === 'WARNING' ? 'bg-amber-100 text-amber-800' :
                              n.type === 'SUCCESS' ? 'bg-emerald-100 text-emerald-800' : 'bg-blue-100 text-blue-800'
                            }`}>
                              {n.type}
                            </span>
                            <span className="text-[10px] text-slate-400">{n.created_at?.slice(0, 16)}</span>
                          </div>
                          <div className="font-semibold text-slate-800 mb-0.5">{n.title}</div>
                          <div className="text-slate-600 text-[11px] line-clamp-2">{n.message}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Role / Persona Switcher */}
            <div className="relative">
              <button
                onClick={() => setIsPersonaMenuOpen(!isPersonaMenuOpen)}
                className="flex items-center gap-2.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 transition"
              >
                <div className="w-6 h-6 rounded-full bg-navy-700 text-white text-[10px] font-bold flex items-center justify-center">
                  {currentUser.avatar}
                </div>
                <div className="text-left hidden sm:block">
                  <div className="text-xs font-semibold text-slate-800 leading-tight">{currentUser.name}</div>
                  <div className="text-[10px] text-slate-500">{currentUser.role}</div>
                </div>
                <Icon name="chevronDown" className="w-3.5 h-3.5 text-slate-400" />
              </button>

              {/* Persona Selector Dropdown */}
              {isPersonaMenuOpen && (
                <div className="absolute right-0 mt-2 w-72 bg-white rounded-xl shadow-2xl border border-slate-200 z-50 overflow-hidden">
                  <div className="p-3 bg-slate-50 border-b border-slate-200">
                    <div className="text-[11px] font-bold text-slate-500 uppercase tracking-wider">Switch Persona / Role</div>
                    <div className="text-xs text-slate-600">Simulate permissions across legal team</div>
                  </div>
                  <div className="p-1 space-y-0.5">
                    {personas.map(p => (
                      <button
                        key={p.id}
                        onClick={() => {
                          setCurrentUser(p);
                          setIsPersonaMenuOpen(false);
                          showToast(`Switched persona to: ${p.name} (${p.role})`, "info");
                        }}
                        className={`w-full text-left p-2.5 rounded-lg flex items-center gap-3 text-xs transition ${
                          currentUser.id === p.id ? 'bg-navy-50 text-navy-900 font-semibold' : 'hover:bg-slate-50 text-slate-700'
                        }`}
                      >
                        <div className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold text-white ${
                          p.role === 'Admin' ? 'bg-rose-600' :
                          p.role === 'Legal Manager' ? 'bg-navy-800' :
                          p.role === 'Legal Executive' ? 'bg-blue-600' : 'bg-slate-600'
                        }`}>
                          {p.avatar}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="truncate font-medium">{p.name}</div>
                          <div className="text-[10px] text-slate-500 truncate">{p.title}</div>
                        </div>
                        {currentUser.id === p.id && (
                          <Icon name="checkCircle" className="w-4 h-4 text-navy-800" />
                        )}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* MAIN BODY VIEW ROUTING */}
        <main className="flex-1 overflow-y-auto p-6">
          {activeTab === 'overview' && (
            <OverviewView
              stats={stats}
              projects={projects}
              approvals={approvals}
              onOpenProject={openProjectProfile}
              onOpenApproval={openApprovalDetail}
              onNewApproval={() => setIsNewApprovalModalOpen(true)}
              onNewProject={() => setIsNewProjectModalOpen(true)}
              onRefresh={fetchData}
            />
          )}

          {activeTab === 'projects' && (
            <ProjectsView
              projects={projects}
              onOpenProject={openProjectProfile}
              onNewProject={() => setIsNewProjectModalOpen(true)}
              globalSearch={globalSearch}
            />
          )}

          {activeTab === 'project-profile' && selectedProjectId && (
            <ProjectProfileView
              projectId={selectedProjectId}
              onBack={() => setActiveTab('projects')}
              onOpenApproval={openApprovalDetail}
              onNewApproval={() => {
                setActiveApprovalForModal({ project_id: selectedProjectId });
                setIsNewApprovalModalOpen(true);
              }}
              onUploadDoc={() => {
                setActiveApprovalForModal({ project_id: selectedProjectId });
                setIsUploadDocModalOpen(true);
              }}
              onRefresh={fetchData}
            />
          )}

          {activeTab === 'all-approvals' && (
            <AllApprovalsView
              approvals={approvals}
              projects={projects}
              authorities={authorities}
              users={users}
              currentUser={currentUser}
              onOpenApproval={openApprovalDetail}
              onNewApproval={() => setIsNewApprovalModalOpen(true)}
              onStatusChange={(appr) => {
                setActiveApprovalForModal(appr);
                setIsStatusModalOpen(true);
              }}
              onAssign={(appr) => {
                setActiveApprovalForModal(appr);
                setIsAssignModalOpen(true);
              }}
              globalSearch={globalSearch}
              onRefresh={fetchData}
            />
          )}

          {activeTab === 'my-approvals' && (
            <MyApprovalsView
              approvals={approvals.filter(a => a.assigned_to_id === currentUser.id)}
              currentUser={currentUser}
              onOpenApproval={openApprovalDetail}
              onStatusChange={(appr) => {
                setActiveApprovalForModal(appr);
                setIsStatusModalOpen(true);
              }}
              onRefresh={fetchData}
            />
          )}

          {activeTab === 'documents' && (
            <DocumentRepositoryView
              documents={documents}
              projects={projects}
              authorities={authorities}
              approvals={approvals}
              currentUser={currentUser}
              onUploadDoc={() => setIsUploadDocModalOpen(true)}
              onPreviewDoc={(id) => setPreviewDocId(id)}
              onRefresh={fetchData}
              globalSearch={globalSearch}
              showToast={showToast}
            />
          )}

          {activeTab === 'deadlines' && (
            <DeadlinesView
              deadlines={deadlines}
              onOpenApproval={openApprovalDetail}
              onAddVerifiedDeadline={() => setIsVerifiedDeadlineModalOpen(true)}
              onRefresh={fetchData}
              currentUser={currentUser}
            />
          )}

          {activeTab === 'reports' && (
            <ReportsView
              projects={projects}
              authorities={authorities}
              users={users}
              stats={stats}
              showToast={showToast}
            />
          )}

          {activeTab === 'users-settings' && (
            <UsersSettingsView
              users={users}
              authorities={authorities}
              currentUser={currentUser}
              onRefresh={fetchData}
              showToast={showToast}
            />
          )}
        </main>
      </div>

      {/* ======================================================================
          SLIDE-OVER / MODAL FOR APPROVAL DETAILS (360-Degree ServiceNow View)
      ====================================================================== */}
      {selectedApprovalId && (
        <ApprovalDetailDrawer
          approvalId={selectedApprovalId}
          currentUser={currentUser}
          users={users}
          onClose={() => setSelectedApprovalId(null)}
          onStatusChange={(appr) => {
            setActiveApprovalForModal(appr);
            setIsStatusModalOpen(true);
          }}
          onAssign={(appr) => {
            setActiveApprovalForModal(appr);
            setIsAssignModalOpen(true);
          }}
          onUploadDoc={(appr) => {
            setActiveApprovalForModal(appr);
            setIsUploadDocModalOpen(true);
          }}
          onPreviewDoc={(id) => setPreviewDocId(id)}
          onRefresh={fetchData}
          showToast={showToast}
        />
      )}

      {/* ======================================================================
          ACTION MODALS
      ====================================================================== */}
      
      {/* 1. Create New Project Modal */}
      {isNewProjectModalOpen && (
        <CreateProjectModal
          onClose={() => setIsNewProjectModalOpen(false)}
          onSuccess={() => {
            setIsNewProjectModalOpen(false);
            fetchData();
            showToast("Project created successfully!");
          }}
          currentUser={currentUser}
        />
      )}

      {/* 2. Create New Approval Request Modal */}
      {isNewApprovalModalOpen && (
        <CreateApprovalModal
          projects={projects}
          authorities={authorities}
          users={users}
          defaultProjectId={activeApprovalForModal?.project_id}
          currentUser={currentUser}
          onClose={() => {
            setIsNewApprovalModalOpen(false);
            setActiveApprovalForModal(null);
          }}
          onSuccess={() => {
            setIsNewApprovalModalOpen(false);
            setActiveApprovalForModal(null);
            fetchData();
            showToast("Statutory approval request created successfully!");
          }}
        />
      )}

      {/* 3. Status Transition Modal (ServiceNow Style) */}
      {isStatusModalOpen && activeApprovalForModal && (
        <StatusTransitionModal
          approval={activeApprovalForModal}
          currentUser={currentUser}
          onClose={() => {
            setIsStatusModalOpen(false);
            setActiveApprovalForModal(null);
          }}
          onSuccess={() => {
            setIsStatusModalOpen(false);
            setActiveApprovalForModal(null);
            fetchData();
            showToast("Approval workflow status updated successfully!");
          }}
        />
      )}

      {/* 4. Reassign Approval Modal */}
      {isAssignModalOpen && activeApprovalForModal && (
        <ReassignModal
          approval={activeApprovalForModal}
          users={users}
          currentUser={currentUser}
          onClose={() => {
            setIsAssignModalOpen(false);
            setActiveApprovalForModal(null);
          }}
          onSuccess={() => {
            setIsAssignModalOpen(false);
            setActiveApprovalForModal(null);
            fetchData();
            showToast("Approval reassigned successfully!");
          }}
        />
      )}

      {/* 5. Upload Document Modal */}
      {isUploadDocModalOpen && (
        <UploadDocumentModal
          projects={projects}
          approvals={approvals}
          defaultProjectId={activeApprovalForModal?.project_id}
          defaultApprovalId={activeApprovalForModal?.id}
          currentUser={currentUser}
          onClose={() => {
            setIsUploadDocModalOpen(false);
            setActiveApprovalForModal(null);
          }}
          onSuccess={() => {
            setIsUploadDocModalOpen(false);
            setActiveApprovalForModal(null);
            fetchData();
            showToast("Document uploaded and linked successfully!");
          }}
        />
      )}

      {/* 6. High Fidelity Document Preview Modal */}
      {previewDocId && (
        <DocumentPreviewModal
          docId={previewDocId}
          onClose={() => setPreviewDocId(null)}
          currentUser={currentUser}
          onVerifySuccess={() => {
            fetchData();
            showToast("Document verification status updated!");
          }}
        />
      )}

      {/* 7. Record Verified Statutory Deadline Modal (Section 6 Requirement) */}
      {isVerifiedDeadlineModalOpen && (
        <VerifiedDeadlineModal
          approvals={approvals}
          currentUser={currentUser}
          onClose={() => setIsVerifiedDeadlineModalOpen(false)}
          onSuccess={() => {
            setIsVerifiedDeadlineModalOpen(false);
            fetchData();
            showToast("Verified official regulatory deadline recorded!");
          }}
        />
      )}

    </div>
  );
}

// ============================================================================
// 5. VIEW COMPONENT: DASHBOARD / OVERVIEW
// ============================================================================
function OverviewView({ stats, projects, approvals, onOpenProject, onOpenApproval, onNewApproval, onNewProject, onRefresh }) {
  if (!stats) return <div className="p-8 text-center text-slate-500">Loading dashboard metrics...</div>;

  const kpis = stats.kpis || {};

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-navy-900 tracking-tight">Legal & Statutory Clearance Dashboard</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Real-time compliance monitoring across construction projects in Hyderabad Metropolitan Region (HMDA, GHMC, TSRERA, Fire, AAI, TSPCB)
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={onRefresh}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-medium transition"
          >
            <Icon name="refreshCw" className="w-3.5 h-3.5" />
            <span>Sync Stats</span>
          </button>
          <button
            onClick={onNewApproval}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded-lg text-xs font-semibold shadow-sm transition"
          >
            <Icon name="plus" className="w-3.5 h-3.5" />
            <span>Initiate Clearance</span>
          </button>
        </div>
      </div>

      {/* 7 Core KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3">
        {[
          { label: 'Total Projects', val: kpis.total_projects, icon: 'projects', color: 'text-navy-900', bg: 'bg-white', border: 'border-slate-200' },
          { label: 'Total Approvals', val: kpis.total_approvals, icon: 'approvals', color: 'text-navy-900', bg: 'bg-white', border: 'border-slate-200' },
          { label: 'Pending Clearances', val: kpis.pending_approvals, icon: 'clock', color: 'text-amber-700', bg: 'bg-amber-50/50', border: 'border-amber-200' },
          { label: 'Approved NOCs', val: kpis.approved_approvals, icon: 'checkCircle', color: 'text-emerald-700', bg: 'bg-emerald-50/50', border: 'border-emerald-200' },
          { label: 'Rejected / Shortfall', val: kpis.rejected_approvals, icon: 'xCircle', color: 'text-rose-700', bg: 'bg-rose-50/50', border: 'border-rose-200' },
          { label: 'Overdue Approvals', val: kpis.overdue_approvals, icon: 'alertTriangle', color: 'text-rose-700 font-extrabold', bg: kpis.overdue_approvals > 0 ? 'bg-rose-100/80 animate-pulse' : 'bg-white', border: 'border-rose-300' },
          { label: 'Upcoming Deadlines', val: kpis.upcoming_deadlines, icon: 'deadlines', color: 'text-blue-700', bg: 'bg-blue-50/50', border: 'border-blue-200' }
        ].map((k, idx) => (
          <div key={idx} className={`p-4 rounded-xl border ${k.border} ${k.bg} shadow-sm transition hover:shadow`}>
            <div className="flex items-center justify-between text-slate-500 mb-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider truncate">{k.label}</span>
              <Icon name={k.icon} className="w-4 h-4 text-slate-400" />
            </div>
            <div className={`text-2xl font-bold tracking-tight ${k.color}`}>
              {k.val}
            </div>
          </div>
        ))}
      </div>

      {/* Visual Analytics Row: Status Distribution & Authority Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        
        {/* Visual Chart 1: Status Distribution */}
        <div className="lg:col-span-5 bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-bold text-navy-900">Approval Status Distribution</h3>
              <p className="text-[11px] text-slate-500">Breakdown of all 9 statutory lifecycle stages</p>
            </div>
            <span className="text-xs font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
              {kpis.total_approvals} Records
            </span>
          </div>

          {/* Segmented Distribution Bars */}
          <div className="space-y-2.5">
            {Object.entries(stats.status_distribution || {}).map(([st, count]) => {
              const pct = kpis.total_approvals > 0 ? Math.round((count / kpis.total_approvals) * 100) : 0;
              return (
                <div key={st} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-700 flex items-center gap-2">
                      <StatusBadge status={st} className="scale-90" />
                    </span>
                    <span className="text-slate-500 text-[11px] font-mono">
                      {count} ({pct}%)
                    </span>
                  </div>
                  <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${
                        st === 'Approved' ? 'bg-emerald-500' :
                        st === 'Clarification Required' ? 'bg-orange-500' :
                        st === 'Rejected' ? 'bg-rose-500' :
                        st === 'Expired' ? 'bg-zinc-600' :
                        st === 'Under Review' ? 'bg-purple-500' :
                        st === 'Submitted' ? 'bg-blue-500' : 'bg-slate-400'
                      }`}
                      style={{ width: `${pct}%` }}
                    ></div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Visual Chart 2: Authority Clearance Breakdown */}
        <div className="lg:col-span-7 bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-bold text-navy-900">Authority-Wise Approval Statistics</h3>
              <p className="text-[11px] text-slate-500">Government departments & municipal sanction desks</p>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-slate-500">
              <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-sm bg-emerald-500"></span>Approved</span>
              <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-sm bg-amber-500"></span>Pending</span>
              <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-sm bg-rose-500"></span>Overdue</span>
            </div>
          </div>

          <div className="space-y-3">
            {(stats.authority_stats || []).map(auth => {
              const total = auth.total_approvals || 0;
              const approvedPct = total > 0 ? (auth.approved_count / total) * 100 : 0;
              const pendingPct = total > 0 ? (auth.pending_count / total) * 100 : 0;
              const overduePct = total > 0 ? (auth.overdue_count / total) * 100 : 0;

              return (
                <div key={auth.id} className="p-2.5 rounded-lg border border-slate-100 hover:bg-slate-50/60 transition">
                  <div className="flex items-center justify-between text-xs mb-1.5">
                    <div className="font-semibold text-navy-900 flex items-center gap-2">
                      <span className="px-1.5 py-0.5 rounded bg-navy-100 text-navy-800 font-mono text-[11px] font-bold">
                        {auth.short_name}
                      </span>
                      <span className="text-slate-600 truncate">{auth.name}</span>
                    </div>
                    <div className="text-[11px] font-mono font-bold text-slate-700">
                      {auth.approved_count}/{total} Cleared
                    </div>
                  </div>

                  {/* Multi-colored Progress Bar */}
                  <div className="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden flex">
                    <div style={{ width: `${approvedPct}%` }} className="bg-emerald-500 h-full" title={`Approved: ${auth.approved_count}`}></div>
                    <div style={{ width: `${pendingPct}%` }} className="bg-amber-400 h-full" title={`Pending: ${auth.pending_count}`}></div>
                    <div style={{ width: `${overduePct}%` }} className="bg-rose-500 h-full" title={`Overdue: ${auth.overdue_count}`}></div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

      </div>

      {/* Two Column Section: Immediate Attention & Recent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        
        {/* Left: Approvals Requiring Immediate Attention */}
        <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 bg-gradient-to-r from-rose-50/50 to-orange-50/50 border-b border-slate-200 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-rose-100 text-rose-700">
                <Icon name="alertTriangle" className="w-4 h-4" />
              </span>
              <div>
                <h3 className="text-sm font-bold text-slate-900">Approvals Requiring Immediate Attention</h3>
                <p className="text-[11px] text-slate-500">Overdue deadlines, pending clarification queries, and approaching statutory milestones</p>
              </div>
            </div>
            <span className="text-xs font-bold px-2 py-0.5 rounded-full bg-rose-600 text-white">
              {(stats.immediate_attention || []).length} Urgent
            </span>
          </div>

          <div className="divide-y divide-slate-100 max-h-96 overflow-y-auto">
            {(stats.immediate_attention || []).length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">All approvals are on track. No urgent flags.</div>
            ) : (
              stats.immediate_attention.map(item => (
                <div
                  key={item.id}
                  onClick={() => onOpenApproval(item.id)}
                  className="p-3.5 hover:bg-slate-50 cursor-pointer transition flex items-center justify-between gap-4"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 mb-1">
                      <span className="font-mono text-xs font-bold text-navy-800">{item.approval_code}</span>
                      <span className="text-xs text-slate-400">•</span>
                      <span className="text-xs font-semibold text-slate-800 truncate">{item.project_name}</span>
                      <span className="text-[10px] px-1.5 py-0.2 rounded bg-slate-100 text-slate-700 font-bold">{item.authority_short_name}</span>
                    </div>
                    <div className="text-xs text-slate-600 font-medium truncate mb-1">
                      {item.approval_type}
                    </div>
                    <div className="flex items-center gap-2">
                      <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        item.urgency_badge === 'danger' ? 'bg-rose-100 text-rose-800 border border-rose-300 font-extrabold' :
                        item.urgency_badge === 'warning' ? 'bg-orange-100 text-orange-800 border border-orange-300' :
                        'bg-blue-100 text-blue-800 border border-blue-300'
                      }`}>
                        {item.attention_reason}
                      </span>
                      <span className="text-[11px] text-slate-400">Assigned: {item.assigned_to_name || 'Unassigned'}</span>
                    </div>
                  </div>

                  <div className="text-right flex-shrink-0">
                    <StatusBadge status={item.current_status} />
                    <div className="text-[11px] text-slate-400 mt-1 font-mono">
                      Due: {item.official_deadline || 'No date'}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Right: Recent Approval Activity Feed */}
        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-blue-100 text-blue-700">
                <Icon name="clock" className="w-4 h-4" />
              </span>
              <div>
                <h3 className="text-sm font-bold text-slate-900">Recent Approval Activity</h3>
                <p className="text-[11px] text-slate-500">Live statutory audit trail & workflow logs</p>
              </div>
            </div>
          </div>

          <div className="p-4 space-y-4 max-h-96 overflow-y-auto">
            {(stats.recent_activities || []).map((act, idx) => (
              <div key={idx} className="flex gap-3 text-xs">
                <div className="w-2 h-2 rounded-full bg-blue-600 mt-1.5 flex-shrink-0"></div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between mb-0.5">
                    <span className="font-semibold text-slate-900">{act.user_name}</span>
                    <span className="text-[10px] text-slate-400 font-mono">{act.created_at?.slice(0, 16)}</span>
                  </div>
                  <div className="text-slate-600 leading-snug">{act.details}</div>
                  {act.approval_code && (
                    <div className="mt-1 flex items-center gap-1.5 text-[11px] text-blue-600 font-mono">
                      <span>{act.approval_code}</span>
                      <span>•</span>
                      <span className="truncate">{act.project_name}</span>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

      </div>

      {/* Project-Wise Approval Statistics Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-bold text-navy-900">Project-Wise Statutory Clearance Progress</h3>
            <p className="text-[11px] text-slate-500">Compliance health & approval rates across active developments</p>
          </div>
          <button
            onClick={onNewProject}
            className="flex items-center gap-1 text-xs font-semibold text-blue-600 hover:text-blue-800"
          >
            <Icon name="plus" className="w-3.5 h-3.5" />
            <span>Add Project</span>
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200">
                <th className="py-3 px-4">Project</th>
                <th className="py-3 px-4">Manager</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-center">Total Approvals</th>
                <th className="py-3 px-4 text-center">Approved</th>
                <th className="py-3 px-4 text-center">Pending</th>
                <th className="py-3 px-4 text-center">Overdue</th>
                <th className="py-3 px-4">Clearance %</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(stats.project_stats || []).map(p => (
                <tr key={p.id} className="hover:bg-slate-50/80 transition">
                  <td className="py-3 px-4">
                    <button
                      onClick={() => onOpenProject(p.id)}
                      className="font-bold text-navy-900 hover:text-blue-600 text-left"
                    >
                      {p.name}
                    </button>
                    <div className="text-[11px] text-slate-400 font-mono">{p.code}</div>
                  </td>
                  <td className="py-3 px-4 text-slate-600 font-medium">{p.project_manager}</td>
                  <td className="py-3 px-4">
                    <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-slate-100 text-slate-700 border border-slate-200">
                      {p.project_status}
                    </span>
                  </td>
                  <td className="py-3 px-4 text-center font-bold text-slate-800 font-mono">{p.total_approvals}</td>
                  <td className="py-3 px-4 text-center font-bold text-emerald-600 font-mono">{p.approved_count}</td>
                  <td className="py-3 px-4 text-center font-bold text-amber-600 font-mono">{p.pending_count}</td>
                  <td className="py-3 px-4 text-center font-bold font-mono">
                    {p.overdue_count > 0 ? (
                      <span className="px-1.5 py-0.5 rounded bg-rose-100 text-rose-700 font-extrabold">{p.overdue_count}</span>
                    ) : (
                      <span className="text-slate-400">0</span>
                    )}
                  </td>
                  <td className="py-3 px-4">
                    <div className="flex items-center gap-2">
                      <div className="w-20 bg-slate-100 rounded-full h-2 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${p.completion_rate >= 80 ? 'bg-emerald-500' : p.completion_rate >= 40 ? 'bg-blue-500' : 'bg-amber-500'}`}
                          style={{ width: `${p.completion_rate}%` }}
                        ></div>
                      </div>
                      <span className="text-[11px] font-mono font-bold text-slate-700">{p.completion_rate}%</span>
                    </div>
                  </td>
                  <td className="py-3 px-4 text-right">
                    <button
                      onClick={() => onOpenProject(p.id)}
                      className="text-xs font-semibold text-blue-600 hover:text-navy-900 flex items-center gap-1 ml-auto"
                    >
                      <span>Profile</span>
                      <Icon name="arrowRight" className="w-3 h-3" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// 6. VIEW COMPONENT: PROJECT DIRECTORY & MANAGEMENT
// ============================================================================
function ProjectsView({ projects, onOpenProject, onNewProject, globalSearch }) {
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [searchTerm, setSearchTerm] = useState(globalSearch || '');

  const filteredProjects = useMemo(() => {
    return projects.filter(p => {
      const matchSearch = searchTerm === '' ||
        p.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
        p.code.toLowerCase().includes(searchTerm.toLowerCase()) ||
        p.location.toLowerCase().includes(searchTerm.toLowerCase()) ||
        p.project_manager.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (p.rera_number && p.rera_number.toLowerCase().includes(searchTerm.toLowerCase()));

      const matchStatus = statusFilter === 'ALL' || p.status === statusFilter;
      return matchSearch && matchStatus;
    });
  }, [projects, searchTerm, statusFilter]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-navy-900 tracking-tight">Project Directory</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Central repository of real estate developments, project profiles, and statutory compliance files
          </p>
        </div>
        <button
          onClick={onNewProject}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded-lg text-xs font-semibold shadow-sm transition"
        >
          <Icon name="plus" className="w-3.5 h-3.5" />
          <span>New Project Profile</span>
        </button>
      </div>

      {/* Filter Bar */}
      <div className="flex flex-col sm:flex-row gap-3 items-center justify-between bg-white p-3 rounded-xl border border-slate-200 shadow-sm">
        <div className="relative flex-1 w-full sm:max-w-md">
          <Icon name="search" className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Filter projects by name, location, code, RERA number..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full bg-slate-50 border border-slate-200 rounded-lg pl-9 pr-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-navy-700 focus:bg-white"
          />
        </div>

        <div className="flex items-center gap-2 w-full sm:w-auto">
          <span className="text-xs font-medium text-slate-500">Status:</span>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 focus:outline-none focus:ring-2 focus:ring-navy-700"
          >
            <option value="ALL">All Statuses ({projects.length})</option>
            <option value="Planning">Planning</option>
            <option value="Statutory Clearance">Statutory Clearance</option>
            <option value="Under Construction">Under Construction</option>
            <option value="Finishing Stage">Finishing Stage</option>
            <option value="Handover">Handover</option>
          </select>
        </div>
      </div>

      {/* Project Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {filteredProjects.map(p => (
          <div
            key={p.id}
            onClick={() => onOpenProject(p.id)}
            className="bg-white rounded-xl border border-slate-200 shadow-sm hover:shadow-md hover:border-navy-300 transition cursor-pointer flex flex-col justify-between overflow-hidden group"
          >
            <div className="p-5">
              <div className="flex items-center justify-between gap-2 mb-2">
                <span className="font-mono text-xs font-bold text-blue-700 bg-blue-50 px-2 py-0.5 rounded border border-blue-200">
                  {p.code}
                </span>
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">
                  {p.status}
                </span>
              </div>

              <h3 className="text-base font-bold text-navy-900 group-hover:text-blue-700 transition line-clamp-1">
                {p.name}
              </h3>
              <p className="text-xs text-slate-500 mt-1 flex items-center gap-1 truncate">
                <span>{p.location}</span>
              </p>

              {/* RERA and Manager Metadata */}
              <div className="mt-4 pt-3 border-t border-slate-100 grid grid-cols-2 gap-2 text-xs">
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400 font-bold">RERA Reg #</div>
                  <div className="font-mono text-[11px] font-bold text-slate-800 truncate">
                    {p.rera_number || 'Under Filing'}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400 font-bold">Manager</div>
                  <div className="font-medium text-slate-800 truncate">{p.project_manager}</div>
                </div>
              </div>

              {/* Clearance Progress */}
              <div className="mt-4 space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-[11px] text-slate-500 font-medium">Statutory Clearances</span>
                  <span className="text-[11px] font-mono font-bold text-navy-900">
                    {p.approved_count || 0} / {p.total_approvals || 0} ({p.completion_rate || 0}%)
                  </span>
                </div>
                <div className="w-full bg-slate-100 h-2 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${
                      (p.completion_rate || 0) >= 80 ? 'bg-emerald-500' :
                      (p.completion_rate || 0) >= 40 ? 'bg-blue-600' : 'bg-amber-500'
                    }`}
                    style={{ width: `${p.completion_rate || 0}%` }}
                  ></div>
                </div>
              </div>
            </div>

            {/* Bottom Card Footer */}
            <div className="px-5 py-3 bg-slate-50/80 border-t border-slate-100 flex items-center justify-between text-xs text-slate-600">
              <span className="font-mono text-[11px]">Started: {p.start_date}</span>
              <span className="font-semibold text-blue-600 group-hover:translate-x-1 transition flex items-center gap-1">
                <span>Open Profile</span>
                <Icon name="arrowRight" className="w-3.5 h-3.5" />
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// ============================================================================
// 7. VIEW COMPONENT: COMPLETE PROJECT PROFILE (Section 2 Requirement)
// ============================================================================
function ProjectProfileView({ projectId, onBack, onOpenApproval, onNewApproval, onUploadDoc, onRefresh }) {
  const [projectData, setProjectData] = useState(null);
  const [activeTab, setActiveTab] = useState('approvals'); // 'approvals' | 'documents' | 'timeline'

  useEffect(() => {
    fetch(`/api/projects/${projectId}`)
      .then(r => r.json())
      .then(d => setProjectData(d))
      .catch(err => console.error(err));
  }, [projectId]);

  if (!projectData) return <div className="p-8 text-center text-slate-500">Loading project profile...</div>;

  return (
    <div className="space-y-6">
      {/* Back button & Action Header */}
      <div className="flex items-center justify-between pb-2 border-b border-slate-200">
        <button
          onClick={onBack}
          className="flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-navy-900 transition"
        >
          <Icon name="chevronRight" className="w-4 h-4 rotate-180" />
          <span>Back to Project Directory</span>
        </button>
        <div className="flex items-center gap-2">
          <button
            onClick={onUploadDoc}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-medium"
          >
            <Icon name="paperclip" className="w-3.5 h-3.5" />
            <span>Upload Project Doc</span>
          </button>
          <button
            onClick={onNewApproval}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded-lg text-xs font-semibold shadow-sm"
          >
            <Icon name="plus" className="w-3.5 h-3.5" />
            <span>Add Statutory Approval</span>
          </button>
        </div>
      </div>

      {/* Complete Project Header Card */}
      <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6">
          <div className="space-y-2">
            <div className="flex items-center gap-2.5">
              <span className="font-mono text-xs font-bold text-blue-700 bg-blue-50 px-2 py-0.5 rounded border border-blue-200">
                {projectData.code}
              </span>
              <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">
                {projectData.status}
              </span>
              <span className="text-xs font-semibold px-2 py-0.5 rounded bg-navy-50 text-navy-800">
                {projectData.project_type}
              </span>
            </div>
            <h1 className="text-2xl font-extrabold text-navy-900 tracking-tight">{projectData.name}</h1>
            <p className="text-xs text-slate-600 max-w-3xl leading-relaxed">{projectData.description}</p>
          </div>

          {/* Compliance Meter */}
          <div className="bg-slate-50 p-4 rounded-xl border border-slate-200 flex-shrink-0 min-w-[220px]">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500 mb-1">Clearance Health</div>
            <div className="flex items-baseline gap-2">
              <span className="text-3xl font-black text-navy-900">{projectData.completion_rate}%</span>
              <span className="text-xs text-slate-500">({projectData.approved_count}/{projectData.total_approvals} NOCs)</span>
            </div>
            <div className="w-full bg-slate-200 h-2 rounded-full overflow-hidden mt-2">
              <div
                className="bg-emerald-500 h-full rounded-full transition-all"
                style={{ width: `${projectData.completion_rate}%` }}
              ></div>
            </div>
          </div>
        </div>

        {/* Detailed Metadata Grid */}
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-4 mt-6 pt-6 border-t border-slate-100 text-xs">
          <div>
            <div className="text-[10px] uppercase font-bold text-slate-400">Location</div>
            <div className="font-medium text-slate-800 mt-0.5">{projectData.location}</div>
          </div>
          <div>
            <div className="text-[10px] uppercase font-bold text-slate-400">RERA Registration</div>
            <div className="font-mono font-bold text-blue-700 mt-0.5">{projectData.rera_number || 'Pending'}</div>
          </div>
          <div>
            <div className="text-[10px] uppercase font-bold text-slate-400">Project Manager</div>
            <div className="font-medium text-slate-800 mt-0.5">{projectData.project_manager}</div>
          </div>
          <div>
            <div className="text-[10px] uppercase font-bold text-slate-400">Start Date</div>
            <div className="font-mono text-slate-800 mt-0.5">{projectData.start_date}</div>
          </div>
          <div>
            <div className="text-[10px] uppercase font-bold text-slate-400">Est. Handover</div>
            <div className="font-mono text-slate-800 mt-0.5">{projectData.estimated_completion || 'TBD'}</div>
          </div>
          <div>
            <div className="text-[10px] uppercase font-bold text-slate-400">Total Built-Up Area</div>
            <div className="font-semibold text-slate-800 mt-0.5">{projectData.total_builtup_area || 'N/A'}</div>
          </div>
        </div>
      </div>

      {/* Profile Tabs */}
      <div className="border-b border-slate-200 flex gap-6 text-sm font-semibold">
        <button
          onClick={() => setActiveTab('approvals')}
          className={`pb-3 border-b-2 flex items-center gap-2 transition ${
            activeTab === 'approvals' ? 'border-navy-800 text-navy-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="approvals" className="w-4 h-4" />
          <span>Associated Statutory Approvals ({projectData.approvals?.length || 0})</span>
        </button>
        <button
          onClick={() => setActiveTab('documents')}
          className={`pb-3 border-b-2 flex items-center gap-2 transition ${
            activeTab === 'documents' ? 'border-navy-800 text-navy-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="documents" className="w-4 h-4" />
          <span>Project Documents ({projectData.documents?.length || 0})</span>
        </button>
        <button
          onClick={() => setActiveTab('timeline')}
          className={`pb-3 border-b-2 flex items-center gap-2 transition ${
            activeTab === 'timeline' ? 'border-navy-800 text-navy-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="clock" className="w-4 h-4" />
          <span>Compliance Timeline ({projectData.activities?.length || 0})</span>
        </button>
      </div>

      {/* Tab 1: Associated Statutory Approvals */}
      {activeTab === 'approvals' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200">
                  <th className="py-3 px-4">Code / Ref #</th>
                  <th className="py-3 px-4">Authority</th>
                  <th className="py-3 px-4">Approval Type</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Assigned To</th>
                  <th className="py-3 px-4">Submission</th>
                  <th className="py-3 px-4">Official Deadline</th>
                  <th className="py-3 px-4">Validity / Expiry</th>
                  <th className="py-3 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {projectData.approvals?.map(appr => (
                  <tr key={appr.id} className="hover:bg-slate-50 transition">
                    <td className="py-3 px-4">
                      <div className="font-mono font-bold text-navy-900">{appr.approval_code}</div>
                      <div className="font-mono text-[11px] text-slate-400">{appr.reference_number || 'Pending Filing'}</div>
                    </td>
                    <td className="py-3 px-4">
                      <span className="px-2 py-0.5 rounded font-bold text-[11px] bg-navy-50 text-navy-800">
                        {appr.authority_short_name}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-semibold text-slate-800 max-w-xs truncate">
                      {appr.approval_type}
                    </td>
                    <td className="py-3 px-4">
                      <StatusBadge status={appr.current_status} />
                    </td>
                    <td className="py-3 px-4 text-slate-600 font-medium">
                      {appr.assigned_to_name || 'Unassigned'}
                    </td>
                    <td className="py-3 px-4 font-mono text-slate-600">{appr.submission_date || '-'}</td>
                    <td className="py-3 px-4 font-mono font-semibold">
                      {appr.official_deadline ? (
                        <span className={appr.official_deadline < '2026-11-18' && !['Approved', 'Rejected', 'Expired'].includes(appr.current_status) ? 'text-rose-600 font-bold' : 'text-slate-700'}>
                          {appr.official_deadline}
                        </span>
                      ) : '-'}
                    </td>
                    <td className="py-3 px-4 font-mono text-slate-600">
                      {appr.validity_expiry_date || '-'}
                      {appr.renewal_required === 1 && (
                        <span className="ml-1 text-[10px] text-blue-600 font-semibold" title="Renewal Required">(Renewal)</span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-right">
                      <button
                        onClick={() => onOpenApproval(appr.id)}
                        className="px-2.5 py-1 bg-navy-50 hover:bg-navy-100 text-navy-800 rounded font-semibold text-xs transition"
                      >
                        Workflow
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 2: Project Documents */}
      {activeTab === 'documents' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {projectData.documents?.map(doc => (
              <div key={doc.id} className="p-4 rounded-lg border border-slate-200 hover:border-navy-300 transition flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 font-bold">{doc.document_code}</span>
                    <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                      doc.verification_status === 'Verified' ? 'bg-emerald-100 text-emerald-800' :
                      doc.verification_status === 'Rejected' ? 'bg-rose-100 text-rose-800' : 'bg-amber-100 text-amber-800'
                    }`}>
                      {doc.verification_status}
                    </span>
                  </div>
                  <h4 className="font-bold text-slate-900 text-xs line-clamp-1">{doc.title}</h4>
                  <p className="text-[11px] text-slate-500 mt-0.5">{doc.category} • {doc.document_type} ({doc.file_size})</p>
                </div>
                <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between">
                  <span className="text-[10px] text-slate-400">By {doc.uploaded_by}</span>
                  <div className="flex items-center gap-1.5">
                    <a
                      href={`/api/documents/${doc.id}/download`}
                      className="p-1.5 rounded hover:bg-slate-100 text-blue-600"
                      title="Download Original File"
                    >
                      <Icon name="download" className="w-4 h-4" />
                    </a>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 3: Timeline & Audit History */}
      {activeTab === 'timeline' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6">
          <div className="space-y-6 relative before:absolute before:inset-0 before:left-3 before:w-0.5 before:bg-slate-200">
            {projectData.activities?.map((act, i) => (
              <div key={i} className="relative flex items-start gap-4 pl-6 text-xs">
                <span className="absolute left-1.5 top-1.5 w-3 h-3 rounded-full bg-navy-800 ring-4 ring-white"></span>
                <div className="bg-slate-50 p-3 rounded-lg border border-slate-200 flex-1">
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-bold text-navy-900">{act.user_name} ({act.user_role})</span>
                    <span className="text-[11px] text-slate-400 font-mono">{act.created_at}</span>
                  </div>
                  <div className="text-slate-700">{act.details}</div>
                  {act.approval_code && (
                    <div className="mt-1 text-[11px] font-mono font-semibold text-blue-600">
                      Approval Ref: {act.approval_code}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 8. VIEW COMPONENT: ALL STATUTORY APPROVALS (Core Module)
// ============================================================================
function AllApprovalsView({ approvals, projects, authorities, users, currentUser, onOpenApproval, onNewApproval, onStatusChange, onAssign, globalSearch, onRefresh }) {
  const [searchTerm, setSearchTerm] = useState(globalSearch || '');
  const [projectFilter, setProjectFilter] = useState('ALL');
  const [authorityFilter, setAuthorityFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [priorityFilter, setPriorityFilter] = useState('ALL');
  const [assignedFilter, setAssignedFilter] = useState('ALL');

  const filtered = useMemo(() => {
    return approvals.filter(a => {
      const matchSearch = searchTerm === '' ||
        a.approval_code.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (a.reference_number && a.reference_number.toLowerCase().includes(searchTerm.toLowerCase())) ||
        a.approval_type.toLowerCase().includes(searchTerm.toLowerCase()) ||
        a.authority_name.toLowerCase().includes(searchTerm.toLowerCase()) ||
        a.project_name.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (a.assigned_to_name && a.assigned_to_name.toLowerCase().includes(searchTerm.toLowerCase()));

      const matchProject = projectFilter === 'ALL' || String(a.project_id) === projectFilter;
      const matchAuthority = authorityFilter === 'ALL' || String(a.authority_id) === authorityFilter;
      const matchStatus = statusFilter === 'ALL' || a.current_status === statusFilter;
      const matchPriority = priorityFilter === 'ALL' || a.priority === priorityFilter;
      const matchAssigned = assignedFilter === 'ALL' || String(a.assigned_to_id) === assignedFilter;

      return matchSearch && matchProject && matchAuthority && matchStatus && matchPriority && matchAssigned;
    });
  }, [approvals, searchTerm, projectFilter, authorityFilter, statusFilter, priorityFilter, assignedFilter]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-navy-900 tracking-tight">Statutory Approval Management</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Central registry of permits, clearance applications, reference numbers, and workflow states across Indian statutory authorities
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={onRefresh}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-medium"
          >
            <Icon name="refreshCw" className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
          {currentUser.role !== 'Management' && (
            <button
              onClick={onNewApproval}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded-lg text-xs font-semibold shadow-sm"
            >
              <Icon name="plus" className="w-3.5 h-3.5" />
              <span>Create Approval Request</span>
            </button>
          )}
        </div>
      </div>

      {/* Advanced Filter Toolbar */}
      <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
          {/* Search Box */}
          <div className="lg:col-span-2 relative">
            <Icon name="search" className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search code, reference #, type, remarks..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg pl-9 pr-3 py-1.5 text-xs focus:ring-2 focus:ring-navy-700 focus:bg-white"
            />
          </div>

          {/* Project Filter */}
          <div>
            <select
              value={projectFilter}
              onChange={(e) => setProjectFilter(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">All Projects ({projects.length})</option>
              {projects.map(p => (
                <option key={p.id} value={String(p.id)}>{p.name}</option>
              ))}
            </select>
          </div>

          {/* Authority Filter */}
          <div>
            <select
              value={authorityFilter}
              onChange={(e) => setAuthorityFilter(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">All Authorities ({authorities.length})</option>
              {authorities.map(a => (
                <option key={a.id} value={String(a.id)}>{a.short_name}</option>
              ))}
            </select>
          </div>

          {/* Status Filter */}
          <div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 font-medium"
            >
              <option value="ALL">All Statuses (9)</option>
              <option value="Draft">Draft</option>
              <option value="Documents Pending">Documents Pending</option>
              <option value="Ready for Submission">Ready for Submission</option>
              <option value="Submitted">Submitted</option>
              <option value="Under Review">Under Review</option>
              <option value="Clarification Required">Clarification Required</option>
              <option value="Approved">Approved</option>
              <option value="Rejected">Rejected</option>
              <option value="Expired">Expired</option>
            </select>
          </div>

          {/* Priority Filter */}
          <div>
            <select
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">All Priorities</option>
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
        </div>

        {/* Quick status tabs pills */}
        <div className="flex flex-wrap gap-1.5 pt-2 border-t border-slate-100 text-xs">
          <span className="text-[11px] font-semibold text-slate-400 mr-2 flex items-center">Quick Presets:</span>
          {[
            { label: 'All Records', val: 'ALL' },
            { label: 'Clarification Required', val: 'Clarification Required' },
            { label: 'Under Review', val: 'Under Review' },
            { label: 'Submitted', val: 'Submitted' },
            { label: 'Approved NOCs', val: 'Approved' },
            { label: 'Expired / Renewal Needed', val: 'Expired' }
          ].map(p => (
            <button
              key={p.val}
              onClick={() => setStatusFilter(p.val)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition ${
                statusFilter === p.val ? 'bg-navy-800 text-white font-bold' : 'bg-slate-100 hover:bg-slate-200 text-slate-700'
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>

      {/* Main Approvals Data Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-3.5 bg-slate-50/80 border-b border-slate-200 flex items-center justify-between text-xs text-slate-500">
          <span>Showing <strong className="text-slate-900 font-mono">{filtered.length}</strong> statutory approval applications</span>
          <span className="text-[11px]">Click any row to open complete 360-degree ServiceNow workflow drawer</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200">
                <th className="py-3 px-4">Approval Code</th>
                <th className="py-3 px-4">Project</th>
                <th className="py-3 px-4">Authority</th>
                <th className="py-3 px-4">Approval Type & Reference #</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Priority</th>
                <th className="py-3 px-4">Assigned To</th>
                <th className="py-3 px-4">Official Deadline</th>
                <th className="py-3 px-4 text-right">Workflow</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map(a => {
                const isOverdue = a.official_deadline && a.official_deadline < '2026-11-18' && !['Approved', 'Rejected', 'Expired'].includes(a.current_status);
                return (
                  <tr
                    key={a.id}
                    className={`hover:bg-slate-50/90 transition cursor-pointer ${isOverdue ? 'bg-rose-50/30' : ''}`}
                    onClick={() => onOpenApproval(a.id)}
                  >
                    <td className="py-3 px-4 font-mono font-bold text-navy-900 whitespace-nowrap">
                      {a.approval_code}
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-900 truncate max-w-[160px]">{a.project_name}</div>
                      <div className="font-mono text-[10px] text-slate-400">{a.project_code}</div>
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap">
                      <span className="px-2 py-0.5 rounded font-bold text-[11px] bg-navy-50 text-navy-800 border border-navy-100">
                        {a.authority_short_name}
                      </span>
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-800 line-clamp-1 max-w-xs">{a.approval_type}</div>
                      <div className="font-mono text-[11px] text-slate-500 truncate">
                        Ref: {a.reference_number || 'Awaiting Filing'}
                      </div>
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap">
                      <StatusBadge status={a.current_status} />
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap">
                      <PriorityBadge priority={a.priority} />
                    </td>
                    <td className="py-3 px-4 text-slate-600 font-medium whitespace-nowrap">
                      {a.assigned_to_name || <span className="text-slate-400 italic">Unassigned</span>}
                    </td>
                    <td className="py-3 px-4 font-mono whitespace-nowrap">
                      {a.official_deadline ? (
                        <div className={isOverdue ? 'text-rose-600 font-bold' : 'text-slate-700'}>
                          {a.official_deadline}
                          {isOverdue && <span className="block text-[10px] text-rose-500 font-bold uppercase">Overdue</span>}
                        </div>
                      ) : (
                        <span className="text-slate-400">-</span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      <div className="flex items-center justify-end gap-1.5">
                        {currentUser.role !== 'Management' && (
                          <button
                            onClick={() => onStatusChange(a)}
                            className="px-2 py-1 bg-white hover:bg-slate-100 border border-slate-200 text-slate-700 rounded text-[11px] font-semibold"
                            title="Update Status"
                          >
                            Status
                          </button>
                        )}
                        <button
                          onClick={() => onOpenApproval(a.id)}
                          className="px-2.5 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-[11px] font-semibold"
                        >
                          View
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// 9. VIEW COMPONENT: MY ASSIGNED APPROVALS
// ============================================================================
function MyApprovalsView({ approvals, currentUser, onOpenApproval, onStatusChange, onRefresh }) {
  const urgentActions = approvals.filter(a => ['Clarification Required', 'Draft', 'Documents Pending'].includes(a.current_status));
  const inProgress = approvals.filter(a => ['Ready for Submission', 'Submitted', 'Under Review'].includes(a.current_status));
  const completed = approvals.filter(a => ['Approved', 'Rejected', 'Expired'].includes(a.current_status));

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-navy-900 tracking-tight">My Assigned Statutory Clearances</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Workload queue for <strong>{currentUser.name}</strong> ({currentUser.role})
          </p>
        </div>
        <button
          onClick={onRefresh}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-medium"
        >
          <Icon name="refreshCw" className="w-3.5 h-3.5" />
          <span>Sync Workload</span>
        </button>
      </div>

      {/* Summary KPI Mini Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-white p-4 rounded-xl border border-orange-200 shadow-sm bg-orange-50/30">
          <div className="text-[11px] font-bold uppercase text-orange-800">Action Required Immediately</div>
          <div className="text-2xl font-bold text-orange-700 mt-1">{urgentActions.length}</div>
          <div className="text-xs text-slate-500 mt-1">Clarifications pending or dossiers incomplete</div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-blue-200 shadow-sm bg-blue-50/30">
          <div className="text-[11px] font-bold uppercase text-blue-800">With Government Desks</div>
          <div className="text-2xl font-bold text-blue-700 mt-1">{inProgress.length}</div>
          <div className="text-xs text-slate-500 mt-1">Submitted & currently under official scrutiny</div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-emerald-200 shadow-sm bg-emerald-50/30">
          <div className="text-[11px] font-bold uppercase text-emerald-800">Completed / Archived</div>
          <div className="text-2xl font-bold text-emerald-700 mt-1">{completed.length}</div>
          <div className="text-xs text-slate-500 mt-1">Sanctioned NOCs on file</div>
        </div>
      </div>

      {/* Action Required Queue */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 bg-orange-50/50 border-b border-orange-100 flex items-center justify-between">
          <div className="font-bold text-orange-900 text-sm flex items-center gap-2">
            <Icon name="alertTriangle" className="w-4 h-4 text-orange-600" />
            <span>Priority Clearance Tasks ({urgentActions.length})</span>
          </div>
        </div>

        <div className="divide-y divide-slate-100">
          {urgentActions.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-500">No urgent clearance tasks awaiting your action.</div>
          ) : (
            urgentActions.map(a => (
              <div key={a.id} className="p-4 hover:bg-slate-50 transition flex items-center justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-mono text-xs font-bold text-navy-900">{a.approval_code}</span>
                    <span className="text-slate-300">•</span>
                    <span className="font-semibold text-slate-800 text-xs">{a.project_name}</span>
                    <span className="px-1.5 py-0.5 rounded bg-navy-50 text-navy-800 font-bold text-[10px]">{a.authority_short_name}</span>
                  </div>
                  <div className="font-semibold text-slate-800 text-xs mb-1">{a.approval_type}</div>
                  <div className="text-xs text-slate-500 line-clamp-1 italic">Remarks: {a.remarks || 'No notes'}</div>
                </div>

                <div className="flex items-center gap-2 flex-shrink-0">
                  <StatusBadge status={a.current_status} />
                  <button
                    onClick={() => onStatusChange(a)}
                    className="px-2.5 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold"
                  >
                    Update Progress
                  </button>
                  <button
                    onClick={() => onOpenApproval(a.id)}
                    className="px-2.5 py-1 bg-white border border-slate-200 hover:bg-slate-100 text-slate-700 rounded text-xs font-semibold"
                  >
                    View
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Under Scrutiny Queue */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
          <div className="font-bold text-navy-900 text-sm">Under Review with Government Authorities ({inProgress.length})</div>
        </div>

        <div className="divide-y divide-slate-100">
          {inProgress.map(a => (
            <div key={a.id} className="p-4 hover:bg-slate-50 transition flex items-center justify-between gap-4">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 mb-1">
                  <span className="font-mono text-xs font-bold text-navy-900">{a.approval_code}</span>
                  <span className="text-slate-300">•</span>
                  <span className="font-semibold text-slate-800 text-xs">{a.project_name}</span>
                  <span className="font-mono text-[11px] text-slate-500">Ref: {a.reference_number}</span>
                </div>
                <div className="text-xs text-slate-800 font-medium">{a.approval_type}</div>
              </div>
              <div className="flex items-center gap-3">
                <div className="text-right text-xs">
                  <div className="text-slate-400 font-mono text-[11px]">Submitted: {a.submission_date}</div>
                  <div className="font-mono font-semibold text-slate-700 text-[11px]">Deadline: {a.official_deadline}</div>
                </div>
                <StatusBadge status={a.current_status} />
                <button
                  onClick={() => onOpenApproval(a.id)}
                  className="px-2.5 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold"
                >
                  View
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// 10. VIEW COMPONENT: CENTRALIZED DOCUMENT REPOSITORY (Meon RERA Inspired)
// ============================================================================
function DocumentRepositoryView({ documents, projects, authorities, approvals, currentUser, onUploadDoc, onPreviewDoc, onRefresh, globalSearch, showToast }) {
  const [searchTerm, setSearchTerm] = useState(globalSearch || '');
  const [projectFilter, setProjectFilter] = useState('ALL');
  const [categoryFilter, setCategoryFilter] = useState('ALL');
  const [authorityFilter, setAuthorityFilter] = useState('ALL');
  const [verificationFilter, setVerificationFilter] = useState('ALL');

  const categories = [
    'Application Forms',
    'Building Plans',
    'NOCs',
    'Registration Certificates',
    'Approval Letters',
    'Supporting Documents',
    'Renewal Documents'
  ];

  const filtered = useMemo(() => {
    return documents.filter(d => {
      const matchSearch = searchTerm === '' ||
        d.title.toLowerCase().includes(searchTerm.toLowerCase()) ||
        d.document_code.toLowerCase().includes(searchTerm.toLowerCase()) ||
        d.project_name.toLowerCase().includes(searchTerm.toLowerCase()) ||
        d.uploaded_by.toLowerCase().includes(searchTerm.toLowerCase());

      const matchProject = projectFilter === 'ALL' || String(d.project_id) === projectFilter;
      const matchCategory = categoryFilter === 'ALL' || d.category === categoryFilter;
      const matchAuthority = authorityFilter === 'ALL' || d.authority_name === authorityFilter;
      const matchVerif = verificationFilter === 'ALL' || d.verification_status === verificationFilter;

      return matchSearch && matchProject && matchCategory && matchAuthority && matchVerif;
    });
  }, [documents, searchTerm, projectFilter, categoryFilter, authorityFilter, verificationFilter]);

  const verifyDoc = async (docId, status) => {
    try {
      const res = await fetch(`/api/documents/${docId}/verify`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          verification_status: status,
          verified_by: currentUser.name,
          user_role: currentUser.role,
          verification_remarks: `Verified during audit by ${currentUser.name}`
        })
      });
      if (res.ok) {
        showToast(`Document marked as ${status}`);
        onRefresh();
      }
    } catch (e) {
      console.error(e);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-navy-900 tracking-tight">Centralized Document Repository</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Statutory sanction orders, architectural plans, fire NOCs, RERA certificates, and compliance dossiers
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={onRefresh}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-medium"
          >
            <Icon name="refreshCw" className="w-3.5 h-3.5" />
            <span>Sync</span>
          </button>
          {currentUser.role !== 'Management' && (
            <button
              onClick={onUploadDoc}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded-lg text-xs font-semibold shadow-sm"
            >
              <Icon name="plus" className="w-3.5 h-3.5" />
              <span>Upload Document</span>
            </button>
          )}
        </div>
      </div>

      {/* Filter Toolbar */}
      <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="relative">
            <Icon name="search" className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search title, document code, user..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg pl-9 pr-3 py-1.5 text-xs focus:ring-2 focus:ring-navy-700 focus:bg-white"
            />
          </div>

          <div>
            <select
              value={projectFilter}
              onChange={(e) => setProjectFilter(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">All Projects ({projects.length})</option>
              {projects.map(p => (
                <option key={p.id} value={String(p.id)}>{p.name}</option>
              ))}
            </select>
          </div>

          <div>
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 font-medium"
            >
              <option value="ALL">All Document Categories</option>
              {categories.map(c => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          <div>
            <select
              value={authorityFilter}
              onChange={(e) => setAuthorityFilter(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">All Authorities</option>
              {authorities.map(a => (
                <option key={a.id} value={a.short_name}>{a.short_name}</option>
              ))}
            </select>
          </div>

          <div>
            <select
              value={verificationFilter}
              onChange={(e) => setVerificationFilter(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 font-medium"
            >
              <option value="ALL">All Verification Statuses</option>
              <option value="Verified">Verified Only</option>
              <option value="Pending">Pending Verification</option>
              <option value="Rejected">Rejected / Revision</option>
            </select>
          </div>
        </div>
      </div>

      {/* Documents Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200">
                <th className="py-3 px-4">Doc Code</th>
                <th className="py-3 px-4">Document Title</th>
                <th className="py-3 px-4">Project</th>
                <th className="py-3 px-4">Category</th>
                <th className="py-3 px-4">Authority</th>
                <th className="py-3 px-4">Version & Size</th>
                <th className="py-3 px-4">Uploaded By & Date</th>
                <th className="py-3 px-4">Verification</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map(doc => (
                <tr key={doc.id} className="hover:bg-slate-50 transition">
                  <td className="py-3 px-4 font-mono font-bold text-navy-900 whitespace-nowrap">
                    {doc.document_code}
                  </td>
                  <td className="py-3 px-4">
                    <div className="font-bold text-slate-900">{doc.title}</div>
                    {doc.approval_code && (
                      <div className="font-mono text-[11px] text-blue-600">
                        Linked: {doc.approval_code} - {doc.approval_type}
                      </div>
                    )}
                  </td>
                  <td className="py-3 px-4 text-slate-700 font-medium whitespace-nowrap">
                    {doc.project_name}
                  </td>
                  <td className="py-3 px-4 whitespace-nowrap">
                    <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-medium text-[11px] border border-slate-200">
                      {doc.category}
                    </span>
                  </td>
                  <td className="py-3 px-4 whitespace-nowrap">
                    <span className="px-2 py-0.5 rounded font-bold text-[11px] bg-navy-50 text-navy-800">
                      {doc.authority_name || 'General'}
                    </span>
                  </td>
                  <td className="py-3 px-4 font-mono text-slate-600 whitespace-nowrap">
                    {doc.version} • {doc.file_size}
                  </td>
                  <td className="py-3 px-4 text-slate-600 whitespace-nowrap">
                    <div>{doc.uploaded_by}</div>
                    <div className="font-mono text-[10px] text-slate-400">{doc.upload_date?.slice(0, 10)}</div>
                  </td>
                  <td className="py-3 px-4 whitespace-nowrap">
                    <span className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                      doc.verification_status === 'Verified' ? 'bg-emerald-50 text-emerald-800 border-emerald-300' :
                      doc.verification_status === 'Rejected' ? 'bg-rose-50 text-rose-800 border-rose-300' :
                      'bg-amber-50 text-amber-800 border-amber-300'
                    }`}>
                      {doc.verification_status}
                    </span>
                  </td>
                  <td className="py-3 px-4 text-right whitespace-nowrap">
                    <div className="flex items-center justify-end gap-1.5">
                      <button
                        onClick={() => onPreviewDoc(doc.id)}
                        className="px-2 py-1 bg-white hover:bg-slate-100 border border-slate-200 text-slate-700 rounded text-xs font-semibold flex items-center gap-1"
                      >
                        <Icon name="eye" className="w-3.5 h-3.5" />
                        <span>Preview</span>
                      </button>
                      <a
                        href={`/api/documents/${doc.id}/download`}
                        className="px-2 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold flex items-center gap-1"
                      >
                        <Icon name="download" className="w-3.5 h-3.5" />
                        <span>Download</span>
                      </a>
                      {['Admin', 'Legal Manager'].includes(currentUser.role) && doc.verification_status === 'Pending' && (
                        <button
                          onClick={() => verifyDoc(doc.id, 'Verified')}
                          className="px-2 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded text-xs font-semibold"
                          title="Verify as Legal Manager"
                        >
                          Verify
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// 11. VIEW COMPONENT: DEADLINES & RENEWALS (Section 6 Requirement)
// ============================================================================
function DeadlinesView({ deadlines, onOpenApproval, onAddVerifiedDeadline, onRefresh, currentUser }) {
  const [activeTab, setActiveTab] = useState('overdue');

  if (!deadlines) return <div className="p-8 text-center text-slate-500">Loading statutory deadline analysis...</div>;

  const summary = deadlines.summary || {};

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-navy-900 tracking-tight">Deadlines & Statutory Renewals Management</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Monitor statutory expiry dates, official submission SLAs, follow-up queues, and record verified regulatory deadlines
          </p>
        </div>
        <div className="flex items-center gap-2">
          {currentUser.role !== 'Management' && (
            <button
              onClick={onAddVerifiedDeadline}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-700 hover:bg-blue-800 text-white rounded-lg text-xs font-semibold shadow-sm transition"
            >
              <Icon name="plus" className="w-3.5 h-3.5" />
              <span>Record Verified Regulatory Date</span>
            </button>
          )}
        </div>
      </div>

      {/* 4 Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        {[
          { id: 'overdue', label: 'Overdue Applications', count: summary.total_overdue, badge: 'Critical Action', bg: 'bg-rose-50 border-rose-300 text-rose-900', numColor: 'text-rose-700' },
          { id: 'upcoming', label: 'Upcoming Deadlines (30d)', count: summary.total_upcoming, badge: 'Approaching', bg: 'bg-blue-50 border-blue-200 text-blue-900', numColor: 'text-blue-700' },
          { id: 'followup', label: 'Awaiting Follow-Up (>25d)', count: summary.total_followup_needed, badge: 'Liaison Needed', bg: 'bg-amber-50 border-amber-200 text-amber-900', numColor: 'text-amber-700' },
          { id: 'renewals', label: 'Certificates Expiring / Renewals', count: summary.total_renewals_due, badge: 'Validity Expiry', bg: 'bg-purple-50 border-purple-200 text-purple-900', numColor: 'text-purple-700' }
        ].map(item => (
          <div
            key={item.id}
            onClick={() => setActiveTab(item.id)}
            className={`p-4 rounded-xl border cursor-pointer transition ${item.bg} ${activeTab === item.id ? 'ring-2 ring-navy-800 shadow' : 'hover:shadow-sm'}`}
          >
            <div className="flex items-center justify-between text-xs mb-1">
              <span className="font-bold text-[11px] uppercase tracking-wider">{item.label}</span>
              <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-white/80">{item.badge}</span>
            </div>
            <div className={`text-2xl font-black ${item.numColor}`}>{item.count}</div>
          </div>
        ))}
      </div>

      {/* Tab 1: Overdue Applications */}
      {activeTab === 'overdue' && (
        <div className="bg-white rounded-xl border border-rose-200 shadow-sm overflow-hidden">
          <div className="p-4 bg-rose-50 border-b border-rose-200 flex items-center justify-between">
            <div>
              <h3 className="font-bold text-rose-900 text-sm flex items-center gap-2">
                <Icon name="alertTriangle" className="w-4 h-4 text-rose-600" />
                <span>Overdue Statutory Clearances</span>
              </h3>
              <p className="text-[11px] text-rose-700">Official statutory deadlines have passed without clearance order</p>
            </div>
          </div>

          <div className="divide-y divide-slate-100">
            {(deadlines.overdue_applications || []).length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">No overdue applications. All statutory clearances are on schedule.</div>
            ) : (
              deadlines.overdue_applications.map(item => (
                <div key={item.id} className="p-4 hover:bg-slate-50 flex items-center justify-between gap-4">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 mb-1">
                      <span className="font-mono text-xs font-bold text-navy-900">{item.approval_code}</span>
                      <span className="text-slate-300">•</span>
                      <span className="font-semibold text-slate-900 text-xs">{item.project_name}</span>
                      <span className="px-1.5 py-0.5 rounded bg-navy-50 text-navy-800 font-bold text-[10px]">{item.authority_short_name}</span>
                    </div>
                    <div className="font-semibold text-slate-800 text-xs mb-1">{item.approval_type}</div>
                    <div className="text-xs text-slate-500">Assigned Executive: <strong>{item.assigned_to_name}</strong></div>
                  </div>
                  <div className="text-right flex-shrink-0">
                    <div className="text-xs font-bold text-rose-700 font-mono">
                      Overdue by {item.days_overdue} day(s)
                    </div>
                    <div className="text-[11px] text-slate-400 font-mono">Deadline: {item.official_deadline}</div>
                    <button
                      onClick={() => onOpenApproval(item.id)}
                      className="mt-2 px-3 py-1 bg-rose-600 hover:bg-rose-700 text-white rounded text-xs font-semibold"
                    >
                      Expedite Case
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Tab 2: Upcoming Deadlines */}
      {activeTab === 'upcoming' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 bg-slate-50 border-b border-slate-200">
            <h3 className="font-bold text-navy-900 text-sm">Upcoming Official Deadlines (Next 30 Days)</h3>
            <p className="text-[11px] text-slate-500">Statutory SLAs and target approval schedules</p>
          </div>

          <div className="divide-y divide-slate-100">
            {deadlines.upcoming_deadlines?.map(item => (
              <div key={item.id} className="p-4 hover:bg-slate-50 flex items-center justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-mono text-xs font-bold text-navy-900">{item.approval_code}</span>
                    <span className="text-slate-300">•</span>
                    <span className="font-semibold text-slate-900 text-xs">{item.project_name}</span>
                    <span className="px-1.5 py-0.5 rounded bg-navy-50 text-navy-800 font-bold text-[10px]">{item.authority_short_name}</span>
                  </div>
                  <div className="font-semibold text-slate-800 text-xs mb-0.5">{item.approval_type}</div>
                  <div className="text-xs text-slate-500">Assigned: {item.assigned_to_name}</div>
                </div>
                <div className="text-right flex-shrink-0">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-bold ${
                    item.days_remaining <= 7 ? 'bg-rose-100 text-rose-800 border border-rose-300' :
                    item.days_remaining <= 15 ? 'bg-orange-100 text-orange-800 border border-orange-300' :
                    'bg-blue-100 text-blue-800'
                  }`}>
                    {item.days_remaining} day(s) remaining
                  </span>
                  <div className="text-[11px] text-slate-400 font-mono mt-1">Due: {item.official_deadline}</div>
                  <button
                    onClick={() => onOpenApproval(item.id)}
                    className="mt-1 px-2.5 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold"
                  >
                    View
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 3: Awaiting Follow-Up */}
      {activeTab === 'followup' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 bg-amber-50/50 border-b border-amber-200">
            <h3 className="font-bold text-amber-900 text-sm">Applications Submitted &gt; 25 Days Without Update</h3>
            <p className="text-[11px] text-amber-700">Physical liaison or RTI enquiry recommended at department desk</p>
          </div>

          <div className="divide-y divide-slate-100">
            {deadlines.awaiting_followup?.map(item => (
              <div key={item.id} className="p-4 hover:bg-slate-50 flex items-center justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-mono text-xs font-bold text-navy-900">{item.approval_code}</span>
                    <span className="font-mono text-[11px] text-slate-500">Ref: {item.reference_number}</span>
                    <span className="px-1.5 py-0.5 rounded bg-navy-50 text-navy-800 font-bold text-[10px]">{item.authority_short_name}</span>
                  </div>
                  <div className="font-semibold text-slate-800 text-xs">{item.approval_type}</div>
                  <div className="text-[11px] text-slate-500 mt-0.5">{item.project_name}</div>
                </div>
                <div className="text-right">
                  <div className="text-xs font-bold text-amber-800 font-mono">
                    Pending for {item.days_pending_with_authority} days
                  </div>
                  <div className="text-[11px] text-slate-400 font-mono">Submitted: {item.submission_date}</div>
                  <button
                    onClick={() => onOpenApproval(item.id)}
                    className="mt-1 px-2.5 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold"
                  >
                    Take Follow-Up Action
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 4: Renewals Due & Expired */}
      {activeTab === 'renewals' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 bg-purple-50/50 border-b border-purple-200">
            <h3 className="font-bold text-purple-900 text-sm">Certificates Approaching Expiry &amp; Renewals Due</h3>
            <p className="text-[11px] text-purple-700">Pre-construction NOCs, Fire renewals, and consent extensions</p>
          </div>

          <div className="divide-y divide-slate-100">
            {deadlines.renewals_due?.map(item => (
              <div key={item.id} className="p-4 hover:bg-slate-50 flex items-center justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-mono text-xs font-bold text-navy-900">{item.approval_code}</span>
                    <span className="font-semibold text-slate-900 text-xs">{item.project_name}</span>
                    <StatusBadge status={item.current_status} />
                  </div>
                  <div className="font-semibold text-slate-800 text-xs">{item.approval_type}</div>
                  <div className="text-[11px] text-slate-500 font-mono mt-0.5">
                    Expiry Date: {item.validity_expiry_date || item.renewal_due_date}
                  </div>
                </div>
                <div className="text-right">
                  {item.current_status === 'Expired' ? (
                    <span className="px-2 py-0.5 rounded bg-rose-100 text-rose-800 font-bold text-xs">EXPIRED</span>
                  ) : (
                    <span className="px-2 py-0.5 rounded bg-purple-100 text-purple-800 font-bold text-xs">
                      {item.days_to_expiry} days to expiry
                    </span>
                  )}
                  <div className="mt-2">
                    <button
                      onClick={() => onOpenApproval(item.id)}
                      className="px-2.5 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold"
                    >
                      File Renewal
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 12. VIEW COMPONENT: REPORTS & CSV EXPORT (Section 7 Requirement)
// ============================================================================
function ReportsView({ projects, authorities, users, stats, showToast }) {
  const [selectedReport, setSelectedReport] = useState('project_status');
  const [reportData, setReportData] = useState(null);

  useEffect(() => {
    fetch('/api/reports/summary')
      .then(r => r.json())
      .then(d => setReportData(d))
      .catch(err => console.error(err));
  }, []);

  const reportsList = [
    { id: 'project_status', label: '1. Project-Wise Approval Status', desc: 'Total clearances, approved, pending, and overdue rates per development' },
    { id: 'authority_status', label: '2. Authority-Wise Compliance Speed', desc: 'Disposal efficiency across HMDA, GHMC, TSRERA, Fire, AAI, TSPCB' },
    { id: 'pending_overdue', label: '3. Pending and Overdue Approvals', desc: 'Action queue of incomplete statutory clearances sorted by urgency' },
    { id: 'employee_assigned', label: '4. Employee-Wise Assigned Workload', desc: 'Clearance distribution across legal managers and executives' },
    { id: 'upcoming_renewals', label: '5. Upcoming Expiries & Renewals Schedule', desc: '5-year validity timelines and renewal obligations' },
    { id: 'all_approvals', label: '6. Master Statutory Approval Directory', desc: 'Complete master registry with fees, challans, and reference numbers' }
  ];

  const handleExportCSV = () => {
    window.location.href = `/api/reports/export-csv?type=${selectedReport}`;
    showToast(`Downloading CSV: ${selectedReport}.csv`);
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-navy-900 tracking-tight">Statutory Reports &amp; Data Export</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Board-ready compliance audits, authority clearance statistics, and RFC-4180 compliant CSV exports
          </p>
        </div>
        <button
          onClick={handleExportCSV}
          className="flex items-center gap-2 px-4 py-2 bg-emerald-700 hover:bg-emerald-800 text-white rounded-lg text-xs font-bold shadow transition"
        >
          <Icon name="download" className="w-4 h-4" />
          <span>Export Selected Report to CSV</span>
        </button>
      </div>

      {/* Selectable Report Types */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
        {reportsList.map(r => (
          <div
            key={r.id}
            onClick={() => setSelectedReport(r.id)}
            className={`p-3.5 rounded-xl border cursor-pointer transition ${
              selectedReport === r.id
                ? 'bg-navy-50 border-navy-700 ring-2 ring-navy-700 shadow-sm'
                : 'bg-white border-slate-200 hover:bg-slate-50'
            }`}
          >
            <div className="flex items-center justify-between mb-1">
              <span className={`text-xs font-bold ${selectedReport === r.id ? 'text-navy-900' : 'text-slate-800'}`}>
                {r.label}
              </span>
              <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-slate-100 text-slate-600 font-bold">CSV</span>
            </div>
            <p className="text-[11px] text-slate-500 leading-snug">{r.desc}</p>
          </div>
        ))}
      </div>

      {/* Dynamic Tabular Preview of Selected Report */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
          <div>
            <h3 className="font-bold text-navy-900 text-sm">
              {reportsList.find(r => r.id === selectedReport)?.label}
            </h3>
            <p className="text-[11px] text-slate-500">Live preview of synchronized data</p>
          </div>
          <button
            onClick={handleExportCSV}
            className="flex items-center gap-1.5 px-3 py-1 bg-white border border-slate-300 hover:bg-slate-50 text-slate-800 rounded text-xs font-semibold"
          >
            <Icon name="download" className="w-3.5 h-3.5" />
            <span>Download CSV</span>
          </button>
        </div>

        <div className="overflow-x-auto p-4">
          {!reportData ? (
            <div className="p-8 text-center text-xs text-slate-500">Loading report data...</div>
          ) : selectedReport === 'project_status' ? (
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 font-semibold text-slate-600 uppercase text-[10px] border-b border-slate-200">
                  <th className="p-2.5">Code</th>
                  <th className="p-2.5">Project Name</th>
                  <th className="p-2.5">Manager</th>
                  <th className="p-2.5 text-center">Total</th>
                  <th className="p-2.5 text-center">Approved</th>
                  <th className="p-2.5 text-center">Submitted</th>
                  <th className="p-2.5 text-center">Under Review</th>
                  <th className="p-2.5 text-center">Clarification</th>
                  <th className="p-2.5 text-center">Overdue</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {reportData.project_report?.map(p => (
                  <tr key={p.id} className="hover:bg-slate-50">
                    <td className="p-2.5 font-mono font-bold text-navy-800">{p.code}</td>
                    <td className="p-2.5 font-semibold text-slate-800">{p.name}</td>
                    <td className="p-2.5 text-slate-600">{p.project_manager}</td>
                    <td className="p-2.5 text-center font-mono font-bold">{p.total_approvals}</td>
                    <td className="p-2.5 text-center font-mono font-bold text-emerald-600">{p.approved}</td>
                    <td className="p-2.5 text-center font-mono text-blue-600">{p.submitted}</td>
                    <td className="p-2.5 text-center font-mono text-purple-600">{p.under_review}</td>
                    <td className="p-2.5 text-center font-mono text-orange-600">{p.clarification_req}</td>
                    <td className="p-2.5 text-center font-mono font-bold text-rose-600">{p.overdue}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : selectedReport === 'authority_status' ? (
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 font-semibold text-slate-600 uppercase text-[10px] border-b border-slate-200">
                  <th className="p-2.5">Authority Code</th>
                  <th className="p-2.5">Department Name</th>
                  <th className="p-2.5">Official Portal</th>
                  <th className="p-2.5 text-center">Total Files</th>
                  <th className="p-2.5 text-center">Approved</th>
                  <th className="p-2.5 text-center">Under Review</th>
                  <th className="p-2.5 text-center">Clarification</th>
                  <th className="p-2.5 text-center">Overdue</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {reportData.authority_report?.map(a => (
                  <tr key={a.id} className="hover:bg-slate-50">
                    <td className="p-2.5 font-mono font-bold text-navy-900">{a.short_name}</td>
                    <td className="p-2.5 font-semibold text-slate-800">{a.name}</td>
                    <td className="p-2.5 text-slate-500">{a.portal_name}</td>
                    <td className="p-2.5 text-center font-mono font-bold">{a.total_approvals}</td>
                    <td className="p-2.5 text-center font-mono font-bold text-emerald-600">{a.approved}</td>
                    <td className="p-2.5 text-center font-mono text-purple-600">{a.under_review}</td>
                    <td className="p-2.5 text-center font-mono text-orange-600">{a.clarification_req}</td>
                    <td className="p-2.5 text-center font-mono font-bold text-rose-600">{a.overdue}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : selectedReport === 'employee_assigned' ? (
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 font-semibold text-slate-600 uppercase text-[10px] border-b border-slate-200">
                  <th className="p-2.5">Employee Name</th>
                  <th className="p-2.5">Role</th>
                  <th className="p-2.5">Email</th>
                  <th className="p-2.5 text-center">Total Assigned</th>
                  <th className="p-2.5 text-center">Completed</th>
                  <th className="p-2.5 text-center">Pending</th>
                  <th className="p-2.5 text-center">Overdue</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {reportData.employee_report?.map(e => (
                  <tr key={e.id} className="hover:bg-slate-50">
                    <td className="p-2.5 font-bold text-navy-900">{e.name}</td>
                    <td className="p-2.5 text-slate-600 font-medium">{e.role}</td>
                    <td className="p-2.5 font-mono text-slate-500">{e.email}</td>
                    <td className="p-2.5 text-center font-mono font-bold">{e.total_assigned}</td>
                    <td className="p-2.5 text-center font-mono font-bold text-emerald-600">{e.completed}</td>
                    <td className="p-2.5 text-center font-mono font-bold text-amber-600">{e.pending}</td>
                    <td className="p-2.5 text-center font-mono font-bold text-rose-600">{e.overdue}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="p-4 text-center text-xs text-slate-600">
              Complete data ready for download. Click the <strong>Download CSV</strong> button above to save the full RFC-4180 export file to your device.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// 13. VIEW COMPONENT: USERS, AUTHORITIES & SETTINGS
// ============================================================================
function UsersSettingsView({ users, authorities, currentUser, onRefresh, showToast }) {
  const [activeTab, setActiveTab] = useState('users');

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="pb-2 border-b border-slate-200">
        <h1 className="text-xl font-bold text-navy-900 tracking-tight">Users, Roles &amp; System Configuration</h1>
        <p className="text-xs text-slate-500 mt-0.5">
          Role-based access configuration, statutory authority directory, and organization compliance governance
        </p>
      </div>

      {/* Tabs */}
      <div className="border-b border-slate-200 flex gap-6 text-sm font-semibold">
        <button
          onClick={() => setActiveTab('users')}
          className={`pb-3 border-b-2 flex items-center gap-2 transition ${
            activeTab === 'users' ? 'border-navy-800 text-navy-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="userCheck" className="w-4 h-4" />
          <span>Legal Department Personnel ({users.length})</span>
        </button>
        <button
          onClick={() => setActiveTab('authorities')}
          className={`pb-3 border-b-2 flex items-center gap-2 transition ${
            activeTab === 'authorities' ? 'border-navy-800 text-navy-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="shield" className="w-4 h-4" />
          <span>Statutory Authority Directory ({authorities.length})</span>
        </button>
        <button
          onClick={() => setActiveTab('profile')}
          className={`pb-3 border-b-2 flex items-center gap-2 transition ${
            activeTab === 'profile' ? 'border-navy-800 text-navy-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="settings" className="w-4 h-4" />
          <span>Corporate Legal Profile &amp; Rules</span>
        </button>
      </div>

      {/* Tab 1: Users Directory */}
      {activeTab === 'users' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
            <div>
              <h3 className="font-bold text-navy-900 text-sm">Legal Department Personnel</h3>
              <p className="text-[11px] text-slate-500">Role assignments, active approvals workload, and security personas</p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 text-slate-500 font-semibold uppercase tracking-wider text-[10px] border-b border-slate-200">
                  <th className="py-3 px-4">Name &amp; Avatar</th>
                  <th className="py-3 px-4">System Role</th>
                  <th className="py-3 px-4">Department</th>
                  <th className="py-3 px-4">Email</th>
                  <th className="py-3 px-4">Contact Phone</th>
                  <th className="py-3 px-4 text-center">Active Approvals</th>
                  <th className="py-3 px-4 text-center">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map(u => (
                  <tr key={u.id} className="hover:bg-slate-50">
                    <td className="py-3 px-4 flex items-center gap-2.5">
                      <div className="w-8 h-8 rounded-full bg-navy-800 text-white font-bold flex items-center justify-center text-xs">
                        {u.avatar}
                      </div>
                      <div>
                        <div className="font-bold text-slate-900">{u.name}</div>
                        <div className="text-[10px] text-slate-400 font-mono">ID: USR-{u.id}</div>
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <span className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
                        u.role === 'Admin' ? 'bg-rose-100 text-rose-800' :
                        u.role === 'Legal Manager' ? 'bg-navy-100 text-navy-800 font-bold' :
                        u.role === 'Legal Executive' ? 'bg-blue-100 text-blue-800' : 'bg-slate-100 text-slate-700'
                      }`}>
                        {u.role}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-slate-600">{u.department}</td>
                    <td className="py-3 px-4 font-mono text-slate-600">{u.email}</td>
                    <td className="py-3 px-4 font-mono text-slate-600">{u.phone}</td>
                    <td className="py-3 px-4 text-center font-mono font-bold text-navy-900">
                      {u.active_assigned_count || 0}
                    </td>
                    <td className="py-3 px-4 text-center">
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                        Active
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 2: Statutory Authorities Directory */}
      {activeTab === 'authorities' && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {authorities.map(a => (
            <div key={a.id} className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
              <div className="flex items-center justify-between">
                <span className="px-2 py-0.5 rounded bg-navy-900 text-white font-mono font-bold text-xs">
                  {a.short_name}
                </span>
                <span className="text-[11px] font-mono font-semibold text-slate-500">
                  {a.approvals_count || 0} Applications
                </span>
              </div>
              <div>
                <h4 className="font-bold text-navy-900 text-sm">{a.name}</h4>
                <p className="text-xs text-slate-600 mt-1 leading-snug">{a.description}</p>
              </div>
              <div className="pt-3 border-t border-slate-100 space-y-1 text-xs">
                <div className="text-slate-500">Portal: <strong className="text-blue-700">{a.portal_name}</strong></div>
                <div className="text-slate-500 font-mono">Email: {a.contact_email}</div>
                <div className="text-slate-500 font-mono">Phone: {a.contact_phone}</div>
                <div className="text-slate-400 text-[11px] mt-1 truncate">{a.address}</div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Tab 3: Corporate Profile */}
      {activeTab === 'profile' && (
        <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm max-w-4xl space-y-4 text-xs">
          <h3 className="text-sm font-bold text-navy-900 uppercase tracking-wider">Enterprise Configuration</h3>
          <div className="grid grid-cols-2 gap-4">
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
              <div className="font-bold text-slate-700">Company Name</div>
              <div className="text-slate-900 font-semibold mt-1">Pride Infrastructure &amp; Developers Pvt. Ltd.</div>
            </div>
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
              <div className="font-bold text-slate-700">Division</div>
              <div className="text-slate-900 font-semibold mt-1">Corporate Legal, Land &amp; Statutory Approvals Division</div>
            </div>
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
              <div className="font-bold text-slate-700">State Jurisdiction</div>
              <div className="text-slate-900 font-semibold mt-1">Telangana State (HMDA, GHMC, TSRERA, SDRFS, TSPCB)</div>
            </div>
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
              <div className="font-bold text-slate-700">Storage Architecture</div>
              <div className="text-slate-900 font-semibold mt-1">Local Development File Repository (Enterprise S3/Blob Ready)</div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 14. 360-DEGREE APPROVAL WORKFLOW DRAWER (ServiceNow Style)
// ============================================================================
function ApprovalDetailDrawer({ approvalId, currentUser, users, onClose, onStatusChange, onAssign, onUploadDoc, onPreviewDoc, onRefresh, showToast }) {
  const [data, setData] = useState(null);
  const [reviewComments, setReviewComments] = useState('');
  const [reviewStatus, setReviewStatus] = useState('Review Approved');

  const fetchDetail = () => {
    fetch(`/api/approvals/${approvalId}`)
      .then(r => r.json())
      .then(d => setData(d))
      .catch(e => console.error(e));
  };

  useEffect(() => {
    fetchDetail();
  }, [approvalId]);

  if (!data) return null;

  const handleInternalReviewSubmit = async () => {
    try {
      const res = await fetch(`/api/approvals/${approvalId}/internal-review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          internal_review_status: reviewStatus,
          internal_reviewer_id: currentUser.id,
          internal_reviewer_name: currentUser.name,
          internal_review_comments: reviewComments,
          user_name: currentUser.name,
          user_role: currentUser.role
        })
      });
      if (res.ok) {
        showToast("Internal review signoff recorded!");
        fetchDetail();
        onRefresh();
      }
    } catch (e) {
      console.error(e);
    }
  };

  return (
    <div className="fixed inset-0 z-50 overflow-hidden bg-slate-900/40 backdrop-blur-sm flex justify-end">
      <div className="w-full max-w-3xl bg-white shadow-2xl flex flex-col h-full animate-in slide-in-from-right duration-200">
        
        {/* Drawer Header */}
        <div className="px-6 py-4 bg-navy-900 text-white flex items-center justify-between flex-shrink-0">
          <div className="min-w-0">
            <div className="flex items-center gap-2 mb-1">
              <span className="font-mono text-xs font-bold text-blue-300 bg-blue-950 px-2 py-0.5 rounded border border-blue-800">
                {data.approval_code}
              </span>
              <span className="text-xs text-slate-400 font-mono">•</span>
              <span className="text-xs font-semibold text-slate-300 truncate">{data.project_name}</span>
              <span className="px-1.5 py-0.2 rounded bg-navy-800 text-slate-300 font-bold text-[10px]">{data.authority_short_name}</span>
            </div>
            <h2 className="text-base font-bold text-white truncate">{data.approval_type}</h2>
          </div>
          <button
            onClick={onClose}
            className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-navy-800 transition"
          >
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        {/* Action Toolbar */}
        <div className="px-6 py-3 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 flex-shrink-0">
          <div className="flex items-center gap-2">
            <StatusBadge status={data.current_status} />
            <PriorityBadge priority={data.priority} />
          </div>
          {currentUser.role !== 'Management' && (
            <div className="flex items-center gap-2">
              <button
                onClick={() => onStatusChange(data)}
                className="px-3 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold shadow-sm transition"
              >
                Change Workflow Stage
              </button>
              {['Admin', 'Legal Manager'].includes(currentUser.role) && (
                <button
                  onClick={() => onAssign(data)}
                  className="px-3 py-1.5 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded text-xs font-medium transition"
                >
                  Reassign
                </button>
              )}
              <button
                onClick={() => onUploadDoc(data)}
                className="px-3 py-1.5 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded text-xs font-medium transition"
              >
                Upload Supporting Doc
              </button>
            </div>
          )}
        </div>

        {/* Drawer Body Scroll */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          
          {/* ServiceNow Stage Progression Visualizer */}
          <div className="bg-slate-50 p-4 rounded-xl border border-slate-200">
            <div className="text-xs font-bold text-navy-900 uppercase tracking-wider mb-2">ServiceNow Lifecycle Pipeline</div>
            <ChevronPipelineTracker currentStatus={data.current_status} />
          </div>

          {/* Key Reference & Official Dates Grid */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="text-xs font-bold text-navy-900 uppercase tracking-wider mb-3">Statutory Metadata &amp; Official Dates</div>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-4 text-xs">
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Application / Ref #</div>
                <div className="font-mono font-bold text-blue-700 mt-0.5">{data.reference_number || 'Pending Submission'}</div>
              </div>
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Submission Date</div>
                <div className="font-mono text-slate-800 mt-0.5">{data.submission_date || 'Not Submitted'}</div>
              </div>
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Official Statutory Deadline</div>
                <div className={`font-mono font-bold mt-0.5 ${
                  data.official_deadline && data.official_deadline < '2026-11-18' && !['Approved', 'Rejected', 'Expired'].includes(data.current_status)
                    ? 'text-rose-600' : 'text-slate-800'
                }`}>
                  {data.official_deadline || 'Not Specified'}
                </div>
              </div>
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Expected Approval Date</div>
                <div className="font-mono text-slate-800 mt-0.5">{data.expected_approval_date || 'TBD'}</div>
              </div>
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Validity / Expiry Date</div>
                <div className="font-mono text-slate-800 mt-0.5">{data.validity_expiry_date || 'N/A'}</div>
              </div>
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Renewal Requirement</div>
                <div className="font-medium text-slate-800 mt-0.5">
                  {data.renewal_required === 1 ? 'Yes (Renewal Due: ' + (data.renewal_due_date || 'TBD') + ')' : 'No Renewal Required'}
                </div>
              </div>
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Assigned Employee</div>
                <div className="font-semibold text-slate-800 mt-0.5">{data.assigned_to_name || 'Unassigned'}</div>
              </div>
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Assigned By</div>
                <div className="text-slate-600 mt-0.5">{data.assigned_by_name || 'Legal Manager'}</div>
              </div>
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-400">Govt Fees &amp; Challan</div>
                <div className="font-mono font-bold text-slate-800 mt-0.5">
                  Rs. {data.fee_amount?.toLocaleString() || '0'} {data.challan_number ? `(${data.challan_number})` : ''}
                </div>
              </div>
            </div>
          </div>

          {/* Remarks & Authority Queries */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="text-xs font-bold text-navy-900 uppercase tracking-wider mb-2">Remarks &amp; Query Audit Trail</div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs font-mono text-slate-800 whitespace-pre-line leading-relaxed max-h-40 overflow-y-auto">
              {data.remarks || 'No remarks added yet.'}
            </div>
          </div>

          {/* ServiceNow Style Internal Review Section */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-xs font-bold text-navy-900 uppercase tracking-wider">Internal Legal Review &amp; Sign-Off</div>
              <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                data.internal_review_status === 'Review Approved' ? 'bg-emerald-100 text-emerald-800' :
                data.internal_review_status === 'Changes Requested' ? 'bg-orange-100 text-orange-800' : 'bg-slate-100 text-slate-700'
              }`}>
                Status: {data.internal_review_status || 'None'}
              </span>
            </div>

            {data.internal_reviewer_name && (
              <div className="text-xs text-slate-600 bg-slate-50 p-2.5 rounded border border-slate-200">
                <div>Reviewed By: <strong>{data.internal_reviewer_name}</strong></div>
                <div className="mt-0.5 italic">Comments: {data.internal_review_comments || 'Approved without caveats.'}</div>
              </div>
            )}

            {['Admin', 'Legal Manager'].includes(currentUser.role) && (
              <div className="pt-2 border-t border-slate-100 space-y-2">
                <div className="flex gap-2">
                  <select
                    value={reviewStatus}
                    onChange={(e) => setReviewStatus(e.target.value)}
                    className="bg-slate-50 border border-slate-200 rounded p-1.5 text-xs text-slate-700 font-semibold"
                  >
                    <option value="Review Approved">Sign-Off: Review Approved</option>
                    <option value="Changes Requested">Sign-Off: Changes Requested</option>
                    <option value="Pending Review">Mark Pending Technical Review</option>
                  </select>
                  <input
                    type="text"
                    placeholder="Enter internal review notes or objections..."
                    value={reviewComments}
                    onChange={(e) => setReviewComments(e.target.value)}
                    className="flex-1 bg-slate-50 border border-slate-200 rounded px-2.5 py-1 text-xs"
                  />
                  <button
                    onClick={handleInternalReviewSubmit}
                    className="px-3 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold"
                  >
                    Save Sign-off
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Linked Statutory Documents */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="flex items-center justify-between mb-3">
              <div className="text-xs font-bold text-navy-900 uppercase tracking-wider">
                Attached Documents &amp; Certificates ({data.documents?.length || 0})
              </div>
              <button
                onClick={() => onUploadDoc(data)}
                className="text-xs text-blue-600 hover:text-blue-800 font-semibold flex items-center gap-1"
              >
                <Icon name="plus" className="w-3.5 h-3.5" />
                <span>Upload</span>
              </button>
            </div>

            <div className="space-y-2">
              {data.documents?.length === 0 ? (
                <div className="text-xs text-slate-400 italic py-2">No documents attached to this approval record.</div>
              ) : (
                data.documents.map(doc => (
                  <div key={doc.id} className="p-2.5 rounded-lg border border-slate-200 hover:bg-slate-50 flex items-center justify-between gap-3 text-xs">
                    <div className="min-w-0 flex-1">
                      <div className="font-bold text-slate-800 truncate">{doc.title}</div>
                      <div className="text-[11px] text-slate-400 font-mono">
                        {doc.document_code} • {doc.category} • {doc.file_size}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 flex-shrink-0">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                        doc.verification_status === 'Verified' ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                      }`}>
                        {doc.verification_status}
                      </span>
                      <button
                        onClick={() => onPreviewDoc(doc.id)}
                        className="p-1 rounded hover:bg-slate-200 text-slate-700"
                        title="Preview"
                      >
                        <Icon name="eye" className="w-3.5 h-3.5" />
                      </button>
                      <a
                        href={`/api/documents/${doc.id}/download`}
                        className="p-1 rounded hover:bg-slate-200 text-blue-600"
                        title="Download"
                      >
                        <Icon name="download" className="w-3.5 h-3.5" />
                      </a>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Activity Logs (Audit Trail) */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="text-xs font-bold text-navy-900 uppercase tracking-wider mb-3">Activity &amp; Audit History</div>
            <div className="space-y-3">
              {data.activities?.map((act, i) => (
                <div key={i} className="text-xs pb-2 border-b border-slate-100 last:border-0 last:pb-0">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900">{act.user_name} ({act.user_role})</span>
                    <span className="text-[10px] text-slate-400 font-mono">{act.created_at}</span>
                  </div>
                  <div className="text-slate-600 mt-0.5">{act.details}</div>
                </div>
              ))}
            </div>
          </div>

        </div>

      </div>
    </div>
  );
}

// ============================================================================
// 15. MODAL: STATUS TRANSITION MODAL (ServiceNow Style Workflow)
// ============================================================================
function StatusTransitionModal({ approval, currentUser, onClose, onSuccess }) {
  const [newStatus, setNewStatus] = useState(approval.current_status);
  const [remarks, setRemarks] = useState('');
  const [refNumber, setRefNumber] = useState(approval.reference_number || '');
  const [submissionDate, setSubmissionDate] = useState(approval.submission_date || '');
  const [officialDeadline, setOfficialDeadline] = useState(approval.official_deadline || '');
  const [validityExpiryDate, setValidityExpiryDate] = useState(approval.validity_expiry_date || '');
  const [loading, setLoading] = useState(false);

  const validStatuses = [
    'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted',
    'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired'
  ];

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await fetch(`/api/approvals/${approval.id}/status`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          new_status: newStatus,
          remarks: remarks,
          user_name: currentUser.name,
          user_role: currentUser.role,
          reference_number: refNumber,
          submission_date: submissionDate,
          official_deadline: officialDeadline,
          validity_expiry_date: validityExpiryDate
        })
      });
      if (res.ok) {
        onSuccess();
      } else {
        const d = await res.json();
        alert(d.error || 'Failed to update status');
      }
    } catch (err) {
      console.error(err);
      alert('Error updating status');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full overflow-hidden border border-slate-200">
        <div className="px-5 py-4 bg-navy-900 text-white flex items-center justify-between">
          <div>
            <h3 className="font-bold text-sm">Update Approval Workflow Stage</h3>
            <p className="text-[11px] text-slate-300 font-mono">{approval.approval_code} - {approval.approval_type}</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          <div>
            <label className="block font-bold text-slate-700 mb-1">New Workflow Status *</label>
            <select
              value={newStatus}
              onChange={(e) => setNewStatus(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2 font-semibold text-navy-900"
            >
              {validStatuses.map(st => (
                <option key={st} value={st}>{st}</option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Application / Ref #</label>
              <input
                type="text"
                placeholder="e.g. TS-FIRE-2026-NOC-8912"
                value={refNumber}
                onChange={(e) => setRefNumber(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Submission Date</label>
              <input
                type="date"
                value={submissionDate}
                onChange={(e) => setSubmissionDate(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Official Statutory Deadline</label>
              <input
                type="date"
                value={officialDeadline}
                onChange={(e) => setOfficialDeadline(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Validity Expiry Date</label>
              <input
                type="date"
                value={validityExpiryDate}
                onChange={(e) => setValidityExpiryDate(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
              />
            </div>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">
              Progress Remarks / Authority Feedback <span className="text-slate-400 font-normal">(Required for audit log)</span>
            </label>
            <textarea
              required
              rows={3}
              placeholder="Detail reasons for status change, authority shortfall notes, or meeting minutes..."
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2 font-sans"
            ></textarea>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded-lg font-bold shadow transition"
            >
              {loading ? 'Saving...' : 'Update Status & Log'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 16. MODAL: REASSIGN APPROVAL (ServiceNow Style)
// ============================================================================
function ReassignModal({ approval, users, currentUser, onClose, onSuccess }) {
  const [assignedToId, setAssignedToId] = useState(approval.assigned_to_id || '');
  const [remarks, setRemarks] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await fetch(`/api/approvals/${approval.id}/assign`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          assigned_to_id: assignedToId ? Number(assignedToId) : null,
          assigned_by_name: currentUser.name,
          user_name: currentUser.name,
          user_role: currentUser.role,
          remarks: remarks
        })
      });
      if (res.ok) {
        onSuccess();
      } else {
        alert('Failed to reassign');
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl max-w-md w-full overflow-hidden border border-slate-200">
        <div className="px-5 py-4 bg-navy-900 text-white flex items-center justify-between">
          <h3 className="font-bold text-sm">Assign / Reassign Approval Case</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          <div>
            <label className="block font-bold text-slate-700 mb-1">Select Responsible Employee *</label>
            <select
              required
              value={assignedToId}
              onChange={(e) => setAssignedToId(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2 font-medium"
            >
              <option value="">-- Unassigned --</option>
              {users.map(u => (
                <option key={u.id} value={u.id}>{u.name} ({u.role})</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Assignment Instructions / SLA</label>
            <textarea
              rows={3}
              placeholder="Specific directives, authority contact person, or urgency deadline notes..."
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
            ></textarea>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded-lg font-bold shadow"
            >
              {loading ? 'Assigning...' : 'Confirm Assignment'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 17. MODAL: CREATE NEW PROJECT
// ============================================================================
function CreateProjectModal({ onClose, onSuccess, currentUser }) {
  const [formData, setFormData] = useState({
    code: '',
    name: '',
    location: '',
    project_manager: '',
    start_date: '2026-11-18',
    estimated_completion: '',
    status: 'Statutory Clearance',
    rera_number: '',
    project_type: 'Residential High-Rise',
    total_builtup_area: '',
    description: ''
  });
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await fetch('/api/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...formData,
          created_by_user: currentUser.name,
          created_by_role: currentUser.role
        })
      });
      if (res.ok) {
        onSuccess();
      } else {
        const d = await res.json();
        alert(d.error || 'Failed to create project');
      }
    } catch (err) {
      console.error(err);
      alert('Error creating project');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl max-w-xl w-full overflow-hidden border border-slate-200">
        <div className="px-5 py-4 bg-navy-900 text-white flex items-center justify-between">
          <h3 className="font-bold text-sm">Register New Construction Project</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-3 text-xs max-h-[80vh] overflow-y-auto">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Project Code *</label>
              <input
                required
                type="text"
                placeholder="e.g. PRJ-HYD-006"
                value={formData.code}
                onChange={(e) => setFormData({ ...formData, code: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono font-bold"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Project Name *</label>
              <input
                required
                type="text"
                placeholder="e.g. Pride Grand Central Towers"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-bold"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Project Location *</label>
              <input
                required
                type="text"
                placeholder="e.g. Kokapet, Neopolis, Hyderabad"
                value={formData.location}
                onChange={(e) => setFormData({ ...formData, location: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Project Manager *</label>
              <input
                required
                type="text"
                placeholder="e.g. Anand Mahindra"
                value={formData.project_manager}
                onChange={(e) => setFormData({ ...formData, project_manager: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Project Stage *</label>
              <select
                value={formData.status}
                onChange={(e) => setFormData({ ...formData, status: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
              >
                <option value="Planning">Planning</option>
                <option value="Statutory Clearance">Statutory Clearance</option>
                <option value="Under Construction">Under Construction</option>
                <option value="Finishing Stage">Finishing Stage</option>
                <option value="Handover">Handover</option>
              </select>
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Project Type</label>
              <select
                value={formData.project_type}
                onChange={(e) => setFormData({ ...formData, project_type: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
              >
                <option value="Residential High-Rise">Residential High-Rise</option>
                <option value="Commercial Tech Park">Commercial Tech Park</option>
                <option value="Luxury Villa Community">Luxury Villa Community</option>
                <option value="Mixed-Use Retail & Corporate">Mixed-Use Retail &amp; Corporate</option>
                <option value="Integrated Township">Integrated Township</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">RERA Registration #</label>
              <input
                type="text"
                placeholder="e.g. P02400009981"
                value={formData.rera_number}
                onChange={(e) => setFormData({ ...formData, rera_number: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Built-Up Area</label>
              <input
                type="text"
                placeholder="e.g. 2.10 Million Sq.Ft"
                value={formData.total_builtup_area}
                onChange={(e) => setFormData({ ...formData, total_builtup_area: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Start Date *</label>
              <input
                required
                type="date"
                value={formData.start_date}
                onChange={(e) => setFormData({ ...formData, start_date: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Estimated Completion</label>
              <input
                type="date"
                value={formData.estimated_completion}
                onChange={(e) => setFormData({ ...formData, estimated_completion: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              />
            </div>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Project Description &amp; Scope</label>
            <textarea
              rows={2}
              placeholder="Overview of towers, floors, amenities, survey numbers..."
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2"
            ></textarea>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded font-bold shadow"
            >
              {loading ? 'Creating...' : 'Register Project'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 18. MODAL: CREATE STATUTORY APPROVAL REQUEST (Core Module)
// ============================================================================
function CreateApprovalModal({ projects, authorities, users, defaultProjectId, currentUser, onClose, onSuccess }) {
  const [formData, setFormData] = useState({
    project_id: defaultProjectId || (projects[0]?.id || ''),
    authority_id: authorities[0]?.id || '',
    approval_type: '',
    reference_number: '',
    submission_date: '',
    current_status: 'Draft',
    assigned_to_id: '',
    expected_approval_date: '',
    official_deadline: '',
    validity_expiry_date: '',
    renewal_required: false,
    renewal_due_date: '',
    priority: 'Medium',
    remarks: '',
    fee_amount: '',
    challan_number: ''
  });
  const [loading, setLoading] = useState(false);

  // Common statutory approval types by authority
  const commonTypes = [
    'HMDA Technical Sanction & Master Plan Sanction',
    'HMDA Layout Approval & Mortgage Release',
    'GHMC Multi-Storeyed Building Plan Sanction',
    'GHMC Plinth Level Inspection Sanction',
    'GHMC Final Occupancy Certificate (OC)',
    'Telangana RERA Project Registration Certificate',
    'Telangana RERA Quarterly Progress Compliance (QPR)',
    'Provisional Fire NOC (High-Rise Pre-Construction)',
    'Final Fire NOC (Post-Construction / Occupancy)',
    'Airports Authority of India (AAI) NOCAS Height Clearance',
    'TSPCB Consent for Establishment (CFE)',
    'TSPCB Consent for Operation (CFO)',
    'TSPCB / SEIAA Environmental Clearance (EC)',
    'HMWSSB Drinking Water Feasibility & Connection NOC',
    'HMWSSB Permanent Sewerage Line Drainage Connection',
    'TSSPDCL Dedicated 33/11 KV Substation Scheme Sanction',
    'Revenue Dept NALA Land Conversion Order'
  ];

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await fetch('/api/approvals', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...formData,
          project_id: Number(formData.project_id),
          authority_id: Number(formData.authority_id),
          assigned_to_id: formData.assigned_to_id ? Number(formData.assigned_to_id) : null,
          created_by_user: currentUser.name,
          created_by_role: currentUser.role
        })
      });
      if (res.ok) {
        onSuccess();
      } else {
        const d = await res.json();
        alert(d.error || 'Failed to create approval request');
      }
    } catch (err) {
      console.error(err);
      alert('Error creating approval request');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl max-w-2xl w-full overflow-hidden border border-slate-200">
        <div className="px-5 py-4 bg-navy-900 text-white flex items-center justify-between">
          <div>
            <h3 className="font-bold text-sm">Create Statutory Approval Request</h3>
            <p className="text-[11px] text-slate-300">File clearance application for HMDA, GHMC, TSRERA, Fire, AAI, TSPCB</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-3.5 text-xs max-h-[82vh] overflow-y-auto">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Select Project *</label>
              <select
                required
                value={formData.project_id}
                onChange={(e) => setFormData({ ...formData, project_id: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
              >
                {projects.map(p => (
                  <option key={p.id} value={p.id}>{p.name} ({p.code})</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Statutory Authority *</label>
              <select
                required
                value={formData.authority_id}
                onChange={(e) => setFormData({ ...formData, authority_id: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
              >
                {authorities.map(a => (
                  <option key={a.id} value={a.id}>{a.short_name} - {a.name}</option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Approval Type / Subject *</label>
            <input
              required
              list="types-list"
              type="text"
              placeholder="e.g. Provisional Fire NOC (High-Rise G+35)"
              value={formData.approval_type}
              onChange={(e) => setFormData({ ...formData, approval_type: e.target.value })}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-bold"
            />
            <datalist id="types-list">
              {commonTypes.map(t => <option key={t} value={t} />)}
            </datalist>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Application / Reference #</label>
              <input
                type="text"
                placeholder="e.g. TS-FIRE-2026-NOC-8912"
                value={formData.reference_number}
                onChange={(e) => setFormData({ ...formData, reference_number: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Initial Status *</label>
              <select
                value={formData.current_status}
                onChange={(e) => setFormData({ ...formData, current_status: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
              >
                <option value="Draft">Draft</option>
                <option value="Documents Pending">Documents Pending</option>
                <option value="Ready for Submission">Ready for Submission</option>
                <option value="Submitted">Submitted</option>
                <option value="Under Review">Under Review</option>
                <option value="Clarification Required">Clarification Required</option>
                <option value="Approved">Approved</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Submission Date</label>
              <input
                type="date"
                value={formData.submission_date}
                onChange={(e) => setFormData({ ...formData, submission_date: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Official Deadline</label>
              <input
                type="date"
                value={formData.official_deadline}
                onChange={(e) => setFormData({ ...formData, official_deadline: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Expected Approval</label>
              <input
                type="date"
                value={formData.expected_approval_date}
                onChange={(e) => setFormData({ ...formData, expected_approval_date: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Assign Responsible Employee</label>
              <select
                value={formData.assigned_to_id}
                onChange={(e) => setFormData({ ...formData, assigned_to_id: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              >
                <option value="">-- Select Legal Officer --</option>
                {users.map(u => (
                  <option key={u.id} value={u.id}>{u.name} ({u.role})</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Priority</label>
              <select
                value={formData.priority}
                onChange={(e) => setFormData({ ...formData, priority: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
              >
                <option value="Low">Low</option>
                <option value="Medium">Medium</option>
                <option value="High">High</option>
                <option value="Critical">Critical</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Government Fee (INR)</label>
              <input
                type="number"
                placeholder="e.g. 75000"
                value={formData.fee_amount}
                onChange={(e) => setFormData({ ...formData, fee_amount: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Challan / Receipt #</label>
              <input
                type="text"
                placeholder="e.g. CHL-FIRE-2026-09"
                value={formData.challan_number}
                onChange={(e) => setFormData({ ...formData, challan_number: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono"
              />
            </div>
          </div>

          <div className="p-3 bg-slate-50 rounded-lg border border-slate-200 space-y-2">
            <div className="flex items-center gap-2">
              <input
                type="checkbox"
                id="renew_req"
                checked={formData.renewal_required}
                onChange={(e) => setFormData({ ...formData, renewal_required: e.target.checked })}
                className="rounded border-slate-300 text-navy-800"
              />
              <label htmlFor="renew_req" className="font-bold text-slate-800 cursor-pointer">
                Renewal Monitoring Required (e.g. 3-Year / 5-Year Expiry)
              </label>
            </div>
            {formData.renewal_required && (
              <div className="grid grid-cols-2 gap-3 pt-2">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-0.5">Validity Expiry Date</label>
                  <input
                    type="date"
                    value={formData.validity_expiry_date}
                    onChange={(e) => setFormData({ ...formData, validity_expiry_date: e.target.value })}
                    className="w-full bg-white border border-slate-200 rounded p-1.5"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-0.5">Renewal Due Date</label>
                  <input
                    type="date"
                    value={formData.renewal_due_date}
                    onChange={(e) => setFormData({ ...formData, renewal_due_date: e.target.value })}
                    className="w-full bg-white border border-slate-200 rounded p-1.5"
                  />
                </div>
              </div>
            )}
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Initial Remarks / Scope Notes</label>
            <textarea
              rows={2}
              placeholder="Initial notes on drawings, NOC stipulations, or pending documents..."
              value={formData.remarks}
              onChange={(e) => setFormData({ ...formData, remarks: e.target.value })}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2"
            ></textarea>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded font-bold shadow"
            >
              {loading ? 'Submitting...' : 'Create Approval Request'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 19. MODAL: UPLOAD DOCUMENT (Meon RERA Inspired)
// ============================================================================
function UploadDocumentModal({ projects, approvals, defaultProjectId, defaultApprovalId, currentUser, onClose, onSuccess }) {
  const [projectId, setProjectId] = useState(defaultProjectId || (projects[0]?.id || ''));
  const [approvalId, setApprovalId] = useState(defaultApprovalId || '');
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState('Supporting Documents');
  const [authorityName, setAuthorityName] = useState('HMDA');
  const [version, setVersion] = useState('v1.0');
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);

  const categories = [
    'Application Forms',
    'Building Plans',
    'NOCs',
    'Registration Certificates',
    'Approval Letters',
    'Supporting Documents',
    'Renewal Documents'
  ];

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const formData = new FormData();
      formData.append('project_id', projectId);
      if (approvalId) formData.append('approval_id', approvalId);
      formData.append('title', title);
      formData.append('category', category);
      formData.append('authority_name', authorityName);
      formData.append('version', version);
      formData.append('uploaded_by', currentUser.name);
      formData.append('uploaded_by_role', currentUser.role);
      if (file) formData.append('file', file);

      const res = await fetch('/api/documents', {
        method: 'POST',
        body: formData
      });
      if (res.ok) {
        onSuccess();
      } else {
        const d = await res.json();
        alert(d.error || 'Failed to upload document');
      }
    } catch (err) {
      console.error(err);
      alert('Error uploading document');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full overflow-hidden border border-slate-200">
        <div className="px-5 py-4 bg-navy-900 text-white flex items-center justify-between">
          <h3 className="font-bold text-sm">Upload Statutory Document</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-3.5 text-xs">
          <div>
            <label className="block font-bold text-slate-700 mb-1">Document Title *</label>
            <input
              required
              type="text"
              placeholder="e.g. Fire Provisional NOC Sanction Order"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-bold"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Select Project *</label>
              <select
                required
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              >
                {projects.map(p => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Link to Approval Record</label>
              <select
                value={approvalId}
                onChange={(e) => setApprovalId(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              >
                <option value="">-- General Project Document --</option>
                {approvals.filter(a => String(a.project_id) === String(projectId)).map(a => (
                  <option key={a.id} value={a.id}>{a.approval_code} - {a.approval_type}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div className="col-span-2">
              <label className="block font-bold text-slate-700 mb-1">Document Category *</label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
              >
                {categories.map(c => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Version</label>
              <input
                type="text"
                placeholder="v1.0"
                value={version}
                onChange={(e) => setVersion(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono"
              />
            </div>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Issuing Authority</label>
            <input
              type="text"
              placeholder="e.g. Fire Services, HMDA, TSRERA, AAI, TSPCB..."
              value={authorityName}
              onChange={(e) => setAuthorityName(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2"
            />
          </div>

          {/* File Picker */}
          <div>
            <label className="block font-bold text-slate-700 mb-1">Select File (PDF, DWG, DOCX, PNG) *</label>
            <input
              type="file"
              onChange={(e) => setFile(e.target.files[0])}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 text-xs file:mr-3 file:py-1 file:px-3 file:rounded file:border-0 file:text-xs file:font-semibold file:bg-navy-800 file:text-white hover:file:bg-navy-900"
            />
            <p className="text-[10px] text-slate-400 mt-1">If no physical file is chosen, a high-fidelity simulated statutory record will be created.</p>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded font-bold shadow"
            >
              {loading ? 'Uploading...' : 'Save & Archive'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 20. MODAL: HIGH FIDELITY DOCUMENT PREVIEW
// ============================================================================
function DocumentPreviewModal({ docId, onClose, currentUser, onVerifySuccess }) {
  const [doc, setDoc] = useState(null);

  useEffect(() => {
    fetch(`/api/documents/${docId}/preview`)
      .then(r => r.json())
      .then(d => setDoc(d))
      .catch(e => console.error(e));
  }, [docId]);

  if (!doc) return null;

  const handleVerify = async (status) => {
    try {
      const res = await fetch(`/api/documents/${docId}/verify`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          verification_status: status,
          verified_by: currentUser.name,
          user_role: currentUser.role,
          verification_remarks: `Verified during audit by ${currentUser.name}`
        })
      });
      if (res.ok) {
        onVerifySuccess();
        onClose();
      }
    } catch (e) {
      console.error(e);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl max-w-3xl w-full max-h-[90vh] flex flex-col overflow-hidden border border-slate-200 animate-in zoom-in-95 duration-150">
        
        {/* Header */}
        <div className="px-5 py-3.5 bg-navy-900 text-white flex items-center justify-between flex-shrink-0">
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs font-bold text-blue-300">{doc.document_code}</span>
              <span className="text-slate-400">•</span>
              <span className="text-xs text-slate-300 font-semibold">{doc.project_name}</span>
            </div>
            <h3 className="font-bold text-sm text-white">{doc.title}</h3>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        {/* Metadata Strip */}
        <div className="px-5 py-2.5 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 text-xs flex-shrink-0">
          <div className="flex items-center gap-3">
            <span className="font-semibold text-slate-700">Category: <strong className="text-navy-900">{doc.category}</strong></span>
            <span className="text-slate-300">|</span>
            <span className="font-semibold text-slate-700">Authority: <strong className="text-navy-900">{doc.authority_name || 'General'}</strong></span>
            <span className="text-slate-300">|</span>
            <span className="font-mono text-slate-500">{doc.version} ({doc.file_size})</span>
          </div>

          <div className="flex items-center gap-2">
            <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
              doc.verification_status === 'Verified' ? 'bg-emerald-100 text-emerald-800' :
              doc.verification_status === 'Rejected' ? 'bg-rose-100 text-rose-800' : 'bg-amber-100 text-amber-800'
            }`}>
              {doc.verification_status}
            </span>
            <a
              href={`/api/documents/${doc.id}/download`}
              className="px-2.5 py-1 bg-navy-800 hover:bg-navy-900 text-white rounded text-xs font-semibold flex items-center gap-1"
            >
              <Icon name="download" className="w-3.5 h-3.5" />
              <span>Download File</span>
            </a>
          </div>
        </div>

        {/* Document Content Paper Simulation */}
        <div className="flex-1 overflow-y-auto p-6 bg-slate-100">
          <div className="bg-white p-8 rounded-lg shadow-md border border-slate-300 max-w-2xl mx-auto font-mono text-xs text-slate-800 whitespace-pre-wrap leading-relaxed min-h-[400px]">
            {/* Government / Corporate Letterhead Stamp */}
            <div className="pb-4 mb-4 border-b-2 border-slate-800 flex items-center justify-between">
              <div>
                <div className="font-sans font-black text-sm text-navy-900 tracking-wider">
                  PRIDE INFRASTRUCTURE &amp; DEVELOPERS
                </div>
                <div className="font-sans text-[10px] text-slate-500 uppercase tracking-widest">
                  Statutory &amp; Legal Compliance Archives
                </div>
              </div>
              <div className="text-right">
                <div className="font-sans text-[10px] text-emerald-700 font-bold border border-emerald-500 px-2 py-0.5 rounded uppercase">
                  Digital Archive Verified
                </div>
              </div>
            </div>

            {doc.preview_content}
          </div>
        </div>

        {/* Footer Actions */}
        {['Admin', 'Legal Manager'].includes(currentUser.role) && doc.verification_status === 'Pending' && (
          <div className="px-5 py-3 bg-white border-t border-slate-200 flex items-center justify-between text-xs flex-shrink-0">
            <span className="text-slate-500 italic">As Legal Manager, verify or reject this statutory document:</span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => handleVerify('Rejected')}
                className="px-3 py-1.5 bg-rose-50 border border-rose-300 text-rose-800 hover:bg-rose-100 rounded font-semibold"
              >
                Reject / Require Revision
              </button>
              <button
                onClick={() => handleVerify('Verified')}
                className="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded font-bold shadow"
              >
                Verify &amp; Certify Document
              </button>
            </div>
          </div>
        )}

      </div>
    </div>
  );
}

// ============================================================================
// 21. MODAL: RECORD VERIFIED STATUTORY DEADLINE (Section 6 Requirement)
// ============================================================================
function VerifiedDeadlineModal({ approvals, currentUser, onClose, onSuccess }) {
  const [approvalId, setApprovalId] = useState(approvals[0]?.id || '');
  const [actReference, setActReference] = useState('');
  const [verifiedDate, setVerifiedDate] = useState('2026-12-15');
  const [regulatoryNotes, setRegulatoryNotes] = useState('');
  const [loading, setLoading] = useState(false);

  const statutoryActPresets = [
    'TS-bPASS Act 2020, Section 7 - Mandatory 21-Day Period for Disposal',
    'Telangana Fire Services Act 1999, Section 13(2) & Rules - 15-Day Shortfall Response Period',
    'Telangana Electricity Regulatory Commission Distribution Code 2014, Regulation 4.2 - 60-Day SLA',
    'RERA Act 2016, Section 5 - 30-Day Mandatory Statutory Registration Timeline',
    'Water (P&CP) Act 1974 & Air Act 1981, Section 25 - 120-Day Statutory CFE Scrutiny Window',
    'AAI (Height Restrictions for Safeguarding of Aircraft Operations) Rules 2015, Schedule-II'
  ];

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await fetch('/api/deadlines/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          approval_id: Number(approvalId),
          statutory_act_reference: actReference,
          verified_deadline_date: verifiedDate,
          entered_by: currentUser.name,
          user_role: currentUser.role,
          regulatory_notes: regulatoryNotes
        })
      });
      if (res.ok) {
        onSuccess();
      } else {
        const d = await res.json();
        alert(d.error || 'Failed to record verified deadline');
      }
    } catch (err) {
      console.error(err);
      alert('Error recording verified deadline');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full overflow-hidden border border-slate-200">
        <div className="px-5 py-4 bg-navy-900 text-white flex items-center justify-between">
          <div>
            <h3 className="font-bold text-sm">Record Verified Statutory Deadline</h3>
            <p className="text-[11px] text-slate-300">Section 6: Cite official regulatory Act/Rule citation</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          <div>
            <label className="block font-bold text-slate-700 mb-1">Select Approval Record *</label>
            <select
              required
              value={approvalId}
              onChange={(e) => setApprovalId(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
            >
              {approvals.map(a => (
                <option key={a.id} value={a.id}>{a.approval_code} - {a.project_name} ({a.approval_type})</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Statutory Act &amp; Section Citation *</label>
            <input
              required
              list="act-presets"
              type="text"
              placeholder="e.g. TS-bPASS Act 2020, Section 7 - Mandatory 21-Day Period"
              value={actReference}
              onChange={(e) => setActReference(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-bold"
            />
            <datalist id="act-presets">
              {statutoryActPresets.map(p => <option key={p} value={p} />)}
            </datalist>
            <p className="text-[10px] text-slate-400 mt-1">Select from standard presets or input official gazette / rule reference.</p>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Verified Regulatory Deadline Date *</label>
            <input
              required
              type="date"
              value={verifiedDate}
              onChange={(e) => setVerifiedDate(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono font-bold"
            />
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Legal Officer Verification Notes</label>
            <textarea
              rows={3}
              placeholder="Cite notice date, government circular number, or reason for calculating this deadline..."
              value={regulatoryNotes}
              onChange={(e) => setRegulatoryNotes(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2"
            ></textarea>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-navy-800 hover:bg-navy-900 text-white rounded font-bold shadow"
            >
              {loading ? 'Recording...' : 'Record Verified Deadline'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// MOUNT APPLICATION
// ============================================================================
const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(<App />);
