import React, { useState, useEffect } from 'react';
import SidebarRail from './components/SidebarRail';
import Dashboard from './components/Dashboard';
import TranscribeHub from './components/TranscribeHub';
import TranscriptStudio from './components/TranscriptStudio';
import SettingsModal from './components/SettingsModal';
import { Search, Sliders, Bell } from 'lucide-react';

export default function App() {
  const [activeTab, setActiveTab] = useState('transcribe');
  const [studioFolder, setStudioFolder] = useState('');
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
        <header className="h-12 border-b border-slate-800/80 px-6 flex items-center justify-between text-xs text-slate-400 bg-dark-950/75 backdrop-blur-md sticky top-0 z-20 select-none">
          <div className="flex items-center gap-2">
            <span dir="ltr" className="text-slate-300 font-semibold font-mono tracking-tight">VideoTranscriber</span>
            <span className="text-slate-600">/</span>
            <span className={`text-cyan-400 font-bold ${isAr ? 'font-sans text-xs' : 'font-mono uppercase tracking-wider text-[11px]'}`}>
              {activeTab === 'transcribe' ? (isAr ? 'قائمة المعالجة' : 'Batch Queue') :
               activeTab === 'studio' ? (isAr ? 'استوديو النصوص' : 'Transcript Workbench') :
               (isAr ? 'مؤشرات النظام' : 'Telemetry & Stats')}
            </span>
          </div>

          <div className="flex items-center gap-3">
            {jobProgress?.active && (
              <div dir="ltr" className="flex items-center gap-2 px-2.5 py-1 rounded-full bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 text-[11px] font-mono shadow-sm shadow-cyan-500/10">
                <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-dotBlink"></span>
                <span>Active: {jobProgress.total_percent}%</span>
              </div>
            )}

            <button
              onClick={() => setIsSettingsOpen(true)}
              className="p-1.5 rounded-lg hover:bg-slate-800/80 text-slate-400 hover:text-cyan-300 border border-transparent hover:border-slate-700/70 transition-colors"
              title={isAr ? 'الإعدادات المتقدمة' : 'Engine Settings'}
              aria-label={isAr ? 'الإعدادات المتقدمة' : 'Engine Settings'}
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
              initialFolder={studioFolder}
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
              onOpenStudio={(folderName) => {
                if (typeof folderName === 'string' && folderName) {
                  setStudioFolder(folderName);
                }
                setActiveTab('studio');
              }}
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
