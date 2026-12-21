import React from 'react';
import { 
  Layers, FileText, Activity, Sliders, Cpu, HardDrive, 
  Globe, Shield, Sparkles, ChevronRight 
} from 'lucide-react';

export default function SidebarRail({ 
  activeTab, 
  setActiveTab, 
  hardware, 
  lang, 
  setLang, 
  onOpenSettings,
  pendingJobsCount = 0
}) {
  const isAr = lang === 'ar';

  return (
    <aside className="w-64 flex-shrink-0 flex flex-col justify-between border-e border-slate-800/80 bg-dark-950/95 h-screen sticky top-0 select-none z-30">
      
      {/* Top Brand Header */}
      <div className="p-4 space-y-6">
        
        {/* Brand Bar */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-600 to-cyan-500 flex items-center justify-center font-extrabold text-white shadow-md shadow-cyan-500/20 text-sm">
              VT
            </div>
            <div>
              <div dir="ltr" className="flex items-center gap-1.5">
                <span className="font-bold text-sm text-white tracking-tight">Transcriber</span>
                <span className="text-[10px] uppercase font-mono px-1.5 py-0.2 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/25">
                  v2.0
                </span>
              </div>
              <span dir="ltr" className="text-[10px] text-slate-400 block -mt-0.5 text-start">Whisper GPU Studio</span>
            </div>
          </div>

          {/* Language Switcher */}
          <button
            onClick={() => setLang(isAr ? 'en' : 'ar')}
            className="flex items-center gap-1 px-2 py-1 rounded bg-dark-900 hover:bg-slate-800 text-slate-300 text-[11px] border border-slate-800 transition-colors"
          >
            <Globe className="w-3 h-3 text-blue-400" />
            <span className="font-semibold">{isAr ? 'EN' : 'عربي'}</span>
          </button>
        </div>

        {/* Navigation Rail */}
        <div className="space-y-1">
          <div className="px-2 text-[10px] uppercase tracking-wider text-slate-400 font-semibold mb-1.5">
            {isAr ? 'بيئة العمل' : 'Workspace'}
          </div>

          {/* Tab 1: Queue & Batch */}
          <button
            onClick={() => setActiveTab('transcribe')}
            className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium transition-all ${
              activeTab === 'transcribe'
                ? 'bg-blue-600/15 text-blue-400 border border-blue-500/30 font-semibold'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
            }`}
          >
            <div className="flex items-center gap-2.5">
              <Layers className="w-4 h-4 text-blue-400" />
              <span>{isAr ? 'قائمة المعالجة والتحويل' : 'Batch Queue & Engine'}</span>
            </div>
            {pendingJobsCount > 0 ? (
              <span className="px-1.5 py-0.2 rounded-full bg-blue-500/20 text-blue-400 text-[10px] font-mono">
                {pendingJobsCount}
              </span>
            ) : (
              <span className="kbd-badge">1</span>
            )}
          </button>

          {/* Tab 2: Studio & Transcript Player */}
          <button
            onClick={() => setActiveTab('studio')}
            className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium transition-all ${
              activeTab === 'studio'
                ? 'bg-blue-600/15 text-blue-400 border border-blue-500/30 font-semibold'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
            }`}
          >
            <div className="flex items-center gap-2.5">
              <FileText className="w-4 h-4 text-indigo-400" />
              <span>{isAr ? 'استوديو النصوص والمشغل' : 'Transcript Studio'}</span>
            </div>
            <span className="kbd-badge">2</span>
          </button>

          {/* Tab 3: Telemetry & Overview */}
          <button
            onClick={() => setActiveTab('dashboard')}
            className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium transition-all ${
              activeTab === 'dashboard'
                ? 'bg-blue-600/15 text-blue-400 border border-blue-500/30 font-semibold'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
            }`}
          >
            <div className="flex items-center gap-2.5">
              <Activity className="w-4 h-4 text-emerald-400" />
              <span>{isAr ? 'مؤشرات العتاد والإحصائيات' : 'Telemetry & Stats'}</span>
            </div>
            <span className="kbd-badge">3</span>
          </button>
        </div>

      </div>

      {/* Bottom Hardware Telemetry Dock & Settings */}
      <div className="p-3 border-t border-slate-800/80 bg-dark-900/50 space-y-3">
        
        {/* GPU Telemetry Block */}
        <div className="p-2.5 rounded-lg bg-dark-950/80 border border-slate-800/90 text-xs space-y-2">
          <div className="flex items-center justify-between text-slate-300">
            <div className="flex items-center gap-1.5 truncate max-w-[80%]">
              <Cpu className="w-3.5 h-3.5 text-blue-400 flex-shrink-0" />
              <span className="font-semibold truncate text-[11px]">
                {hardware?.device_name || 'CPU'}
              </span>
            </div>
            <span className={`w-1.5 h-1.5 rounded-full ${hardware?.cuda_available ? 'bg-emerald-400 shadow-sm shadow-emerald-400' : 'bg-amber-400'}`}></span>
          </div>

          {/* VRAM / Memory Status */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-[10px] text-slate-400 font-mono">
              <span>{hardware?.cuda_available ? 'CUDA VRAM' : 'CPU RAM'}</span>
              <span dir="ltr" className="text-slate-200 font-semibold">{hardware?.vram_gb ? `${hardware.vram_gb} GB` : `${hardware?.ram_gb || 16} GB`}</span>
            </div>
            <div className="w-full h-1.5 bg-slate-800/80 rounded-full overflow-hidden">
              <div className={`h-full rounded-full ${hardware?.cuda_available ? 'w-full bg-gradient-to-r from-blue-500 to-cyan-400 opacity-85' : 'w-full bg-amber-500/70'}`}></div>
            </div>
            <div className="flex items-center justify-between text-[10px] text-slate-500">
              <span>{hardware?.cuda_available ? (isAr ? 'تسريع GPU جاهز' : 'GPU Ready') : (isAr ? 'وضع المعالج' : 'CPU Mode')}</span>
              <span dir="ltr" className="font-mono text-emerald-400/90">{hardware?.cuda_available ? 'ONLINE' : 'FALLBACK'}</span>
            </div>
          </div>
        </div>

        {/* Settings button */}
        <button
          onClick={onOpenSettings}
          className="w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs text-slate-400 hover:text-slate-200 hover:bg-slate-800/50 transition-colors"
        >
          <div className="flex items-center gap-2 min-w-0">
            <Sliders className="w-3.5 h-3.5 text-slate-400 flex-shrink-0" />
            <span className="truncate" title={isAr ? 'إعدادات المحرك (VAD, Beam)' : 'Engine Settings (VAD, Beam)'}>
              {isAr ? 'إعدادات المحرك' : 'Engine Settings'}
            </span>
          </div>
          <span dir="ltr" className="kbd-badge">Ctrl+,</span>
        </button>

      </div>

    </aside>
  );
}
