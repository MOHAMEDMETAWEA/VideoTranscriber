import React from 'react';
import { Activity, Cpu, Sliders, Waves, Layers, FileText, Globe } from 'lucide-react';

export default function Navbar({ activeTab, setActiveTab, hardware, lang, setLang, onOpenSettings }) {
  const isAr = lang === 'ar';

  return (
    <header className="sticky top-0 z-40 w-full glass-panel border-b border-slate-800/80 bg-dark-950/80 backdrop-blur-xl">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
        
        {/* Logo & Brand */}
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-cyan-500 via-blue-600 to-indigo-600 flex items-center justify-center shadow-lg shadow-cyan-500/20">
            <Waves className="w-6 h-6 text-white animate-pulse-slow" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-lg font-bold tracking-tight text-white font-sans">VideoTranscriber</span>
              <span className="text-[10px] uppercase font-semibold tracking-wider px-1.5 py-0.5 rounded bg-cyan-500/10 text-cyan-400 border border-cyan-500/30">
                PRO Studio
              </span>
            </div>
            <p className="text-xs text-slate-400 hidden sm:block">
              {isAr ? 'محول الصوت والفيديو إلى نصوص فائق الدقة' : 'Enterprise GPU Speech-to-Text Studio'}
            </p>
          </div>
        </div>

        {/* Navigation Tabs */}
        <nav className="flex items-center gap-1 sm:gap-2 p-1 rounded-xl bg-dark-900/90 border border-slate-800">
          <button
            onClick={() => setActiveTab('dashboard')}
            className={`flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-xs sm:text-sm font-medium transition-all ${
              activeTab === 'dashboard'
                ? 'bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 border border-cyan-500/30 shadow-sm'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
            }`}
          >
            <Activity className="w-4 h-4 text-cyan-400" />
            <span>{isAr ? 'لوحة التحكم' : 'Dashboard'}</span>
          </button>

          <button
            onClick={() => setActiveTab('transcribe')}
            className={`flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-xs sm:text-sm font-medium transition-all ${
              activeTab === 'transcribe'
                ? 'bg-gradient-to-r from-blue-500/20 to-indigo-500/20 text-blue-300 border border-blue-500/30 shadow-sm'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
            }`}
          >
            <Layers className="w-4 h-4 text-blue-400" />
            <span>{isAr ? 'مركز التحويل' : 'Transcribe'}</span>
          </button>

          <button
            onClick={() => setActiveTab('studio')}
            className={`flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-xs sm:text-sm font-medium transition-all ${
              activeTab === 'studio'
                ? 'bg-gradient-to-r from-purple-500/20 to-pink-500/20 text-purple-300 border border-purple-500/30 shadow-sm'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
            }`}
          >
            <FileText className="w-4 h-4 text-purple-400" />
            <span>{isAr ? 'استوديو النصوص' : 'Studio'}</span>
          </button>
        </nav>

        {/* Right Action Icons: Hardware Badge & Settings */}
        <div className="flex items-center gap-2 sm:gap-3">
          {/* Hardware status pill */}
          <div className="hidden md:flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-dark-900 border border-slate-800 text-xs text-slate-300">
            <Cpu className="w-3.5 h-3.5 text-cyan-400" />
            <span>{hardware?.cuda_available ? (hardware.device_name || 'CUDA GPU') : `CPU (${hardware?.cpu_count || 4} cores)`}</span>
            {hardware?.cuda_available && (
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-ping"></span>
            )}
          </div>

          {/* Language Toggle */}
          <button
            onClick={() => setLang(isAr ? 'en' : 'ar')}
            title={isAr ? 'Switch to English' : 'التحويل للعربية'}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-dark-900 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-300 transition-colors"
          >
            <Globe className="w-3.5 h-3.5 text-blue-400" />
            <span>{isAr ? 'EN' : 'عربي'}</span>
          </button>

          {/* Settings Button */}
          <button
            onClick={onOpenSettings}
            title={isAr ? 'الإعدادات المتقدمة' : 'Settings'}
            className="p-2 rounded-lg bg-dark-900 hover:bg-slate-800 border border-slate-800 text-slate-400 hover:text-slate-200 transition-colors"
          >
            <Sliders className="w-4 h-4 text-slate-300" />
          </button>
        </div>

      </div>
    </header>
  );
}
