import React, { useState, useEffect } from 'react';
import SidebarRail from './components/SidebarRail';
import Dashboard from './components/Dashboard';
import TranscribeHub from './components/TranscribeHub';
import TranscriptStudio from './components/TranscriptStudio';
import SettingsModal from './components/SettingsModal';
import { Search, Sliders, Bell } from 'lucide-react';

export default function App() {
  const [activeTab, setActiveTab] = useState('transcribe');
  const [lang, setLang] = useState('ar');
  const [hardware, setHardware] = useState(null);
  const [config, setConfig] = useState(null);
  const [stats, setStats] = useState(null);
  const [transcripts, setTranscripts] = useState([]);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  
  const [jobProgress, setJobProgress] = useState({
    active: false,
    status: 'idle',
    total_percent: 0,
    file_percent: 0,
    logs: [],
  });

  // Sync RTL / LTR
  useEffect(() => {
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
    document.documentElement.lang = lang;
  }, [lang]);

  // Global Keyboard Shortcuts
  useEffect(() => {
    const handleKeyDown = (e) => {
      // Ignore if user is typing in an input or textarea
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;

      if (e.key === '1') setActiveTab('transcribe');
      if (e.key === '2') setActiveTab('studio');
      if (e.key === '3') setActiveTab('dashboard');
      if (e.ctrlKey && e.key === ',') {
        e.preventDefault();
        setIsSettingsOpen(prev => !prev);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Fetch all initial metadata
  const refreshData = () => {
    fetch('/api/hardware').then(r => r.json()).then(setHardware).catch(console.error);
    fetch('/api/config').then(r => r.json()).then(setConfig).catch(console.error);
    fetch('/api/stats').then(r => r.json()).then(setStats).catch(console.error);
    fetch('/api/transcripts').then(r => r.json()).then(setTranscripts).catch(console.error);
  };

  useEffect(() => {
    refreshData();
  }, []);

  // SSE Stream for Real-time Progress
  useEffect(() => {
    const eventSource = new EventSource('/api/progress');

    eventSource.addEventListener('progress', (e) => {
      try {
        const data = JSON.parse(e.data);
        setJobProgress(data);
        if (data.status === 'complete') {
          refreshData();
        }
      } catch (err) {
        console.error('SSE JSON error:', err);
      }
    });

    return () => {
      eventSource.close();
    };
  }, []);

  const handleStartJob = async (jobParams) => {
    try {
      const res = await fetch('/api/transcribe', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(jobParams),
      });
      if (!res.ok) {
        const err = await res.json();
        alert(`Error starting run: ${err.detail || 'Failed'}`);
      }
    } catch (e) {
      alert(`Network error: ${e.message}`);
    }
  };

  const handleCancelJob = async () => {
    try {
      await fetch('/api/transcribe/cancel', { method: 'POST' });
    } catch (e) {
      console.error(e);
    }
  };

  const handleSaveConfig = async (newConfig) => {
    try {
      const res = await fetch('/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newConfig),
      });
      if (res.ok) {
        const data = await res.json();
        setConfig(data.config);
      }
    } catch (e) {
      console.error('Failed to save config:', e);
    }
  };

  const isAr = lang === 'ar';

  return (
    <div className="min-h-screen bg-dark-950 text-slate-100 flex flex-row font-sans selection:bg-blue-600/30 selection:text-blue-200 antialiased">
      
      {/* Docked Left Sidebar Rail */}
      <SidebarRail
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        hardware={hardware}
        lang={lang}
        setLang={setLang}
        onOpenSettings={() => setIsSettingsOpen(true)}
        pendingJobsCount={jobProgress?.active ? 1 : 0}
      />

      {/* Main Studio Viewport */}
      <div className="flex-1 flex flex-col min-w-0 h-screen overflow-y-auto">
        
        {/* Top Slim Studio Header */}
        <header className="h-12 border-b border-slate-800/80 px-6 flex items-center justify-between text-xs text-slate-400 bg-dark-950/60 backdrop-blur-md sticky top-0 z-20 select-none">
          <div className="flex items-center gap-2 font-mono">
            <span className="text-slate-300 font-semibold">VideoTranscriber</span>
            <span>/</span>
            <span className="text-blue-400 font-bold uppercase">
              {activeTab === 'transcribe' ? (isAr ? 'قائمة المعالجة' : 'Batch Queue') :
               activeTab === 'studio' ? (isAr ? 'استوديو النصوص' : 'Transcript Workbench') :
               (isAr ? 'مؤشرات النظام' : 'Telemetry & Stats')}
            </span>
          </div>

          <div className="flex items-center gap-3">
            {jobProgress?.active && (
              <div className="flex items-center gap-2 px-2.5 py-1 rounded bg-blue-500/10 border border-blue-500/20 text-blue-400 text-[11px] font-mono animate-pulse">
                <span className="w-1.5 h-1.5 rounded-full bg-blue-400"></span>
                <span>Active Inference: {jobProgress.total_percent}%</span>
              </div>
            )}

            <button
              onClick={() => setIsSettingsOpen(true)}
              className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-slate-200"
              title={isAr ? 'الإعدادات المتقدمة' : 'Engine Settings'}
            >
              <Sliders className="w-3.5 h-3.5" />
            </button>
          </div>
        </header>

        {/* Content Body */}
        <main className="flex-1 p-4 sm:p-6 max-w-[1600px] w-full mx-auto">
          {activeTab === 'transcribe' && (
            <TranscribeHub
              hardware={hardware}
              config={config}
              jobProgress={jobProgress}
              lang={lang}
              onStartJob={handleStartJob}
              onCancelJob={handleCancelJob}
            />
          )}

          {activeTab === 'studio' && (
            <TranscriptStudio
              transcripts={transcripts}
              lang={lang}
            />
          )}

          {activeTab === 'dashboard' && (
            <Dashboard
              hardware={hardware}
              stats={stats}
              transcripts={transcripts}
              lang={lang}
              onStartNew={() => setActiveTab('transcribe')}
              onOpenStudio={() => setActiveTab('studio')}
            />
          )}
        </main>

      </div>

      {/* Settings Modal */}
      <SettingsModal
        isOpen={isSettingsOpen}
        onClose={() => setIsSettingsOpen(false)}
        config={config}
        onSaveConfig={handleSaveConfig}
        lang={lang}
      />

    </div>
  );
}
