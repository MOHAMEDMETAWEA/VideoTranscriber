import React, { useState, useEffect, useRef } from 'react';
import { 
  Play, Square, RefreshCw, Folder, FileVideo, HardDrive, 
  Cpu, Terminal, AlertCircle, CheckCircle2, Sliders, ChevronDown, 
  Check, Copy, Clock, Zap, Timer, MessageSquare, X, UploadCloud, Info, Sparkles, Youtube
} from 'lucide-react';

function renderLogLine(log) {
  const match = log.match(/^(\[\d{2}:\d{2}:\d{2}\])\s*(.*)$/);
  const ts = match ? match[1] : null;
  const body = match ? match[2] : log;
  let bodyClass = 'text-slate-300';
  if (/\[FAILED\]|❌|ERROR|Traceback|Exception/i.test(body)) {
    bodyClass = 'text-rose-400';
  } else if (/\[OK\]|✅|Finished|All processing finished/i.test(body)) {
    bodyClass = 'text-emerald-400';
  } else if (/Cancel|⏹|⚠️|WARN|rate-limit/i.test(body)) {
    bodyClass = 'text-amber-300';
  } else if (/OCR|on-screen|Model loaded|cuda|Resolved|Scanning/i.test(body)) {
    bodyClass = 'text-cyan-300';
  }
  return (
    <>
      {ts && <span className="text-slate-500 select-none me-1.5">{ts}</span>}
      <span className={bodyClass}>{body}</span>
    </>
  );
}

function formatEta(seconds) {
  if (!seconds || seconds <= 0) return '--:--';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function formatElapsed(seconds) {
  if (!seconds || seconds <= 0) return '00:00';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (h > 0) return `${h}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
}

const STATUS_CONFIG = {
  idle: { label: 'Ready', labelAr: 'جاهز', color: 'text-slate-400', bg: 'status-idle', icon: '⏸' },
  scanning: { label: 'Scanning Files', labelAr: 'جاري الفحص', color: 'text-amber-400', bg: 'status-scanning', icon: '🔍' },
  loading_model: { label: 'Loading AI Model', labelAr: 'تحميل النموذج', color: 'text-purple-400', bg: 'status-loading_model', icon: '🧠' },
  transcribing: { label: 'Transcribing', labelAr: 'جاري التحويل', color: 'text-cyan-400', bg: 'status-transcribing', icon: '🎙' },
  complete: { label: 'Complete', labelAr: 'مكتمل', color: 'text-emerald-400', bg: 'status-complete', icon: '✅' },
  error: { label: 'Error', labelAr: 'خطأ', color: 'text-rose-400', bg: 'status-error', icon: '❌' },
  cancelled: { label: 'Cancelled', labelAr: 'ملغي', color: 'text-orange-400', bg: 'status-cancelled', icon: '⏹' },
};

const PROMPT_PRESETS = [
  {
    id: 'networking',
    title: '🌐 Cisco / Huawei IT',
    titleAr: '🌐 شبكات وسيسكو وهواوي',
    text: 'Huawei HCIA Datacom, Cisco CCNA, Network, Router, Switch, IP, VLAN, OSPF, BGP, Firewall, Packet, Frame, CLI, encapsulation, TCP, UDP, subnet, سيسكو، هواوي، شبكات، راوتر، سويتش، ليفل، بروفيشنال',
  },
  {
    id: 'programming',
    title: '💻 Software & Web',
    titleAr: '💻 برمجيات وويب',
    text: 'JavaScript, TypeScript, React, Python, Backend, Frontend, API, Database, Git, Docker, Framework, Cloud, Linux, كود، برمجة، داتا بيز، سيرفر',
  },
  {
    id: 'arabic_colloquial',
    title: '🎓 Arabic Lectures',
    titleAr: '🎓 محاضرات عامة (مصري/عربي)',
    text: 'يعني، تمام، دلوقتي، الفكرة، المحاضرة، زي ما قلنا، نقطة مهمة، بالتفصيل، مثال، الخطوة التالية، سؤال، إجابة',
  },
  {
    id: 'medical',
    title: '🏥 Medical & Biology',
    titleAr: '🏥 طب وبيولوجيا',
    text: 'Anatomy, Physiology, Pathology, Pharmacology, Diagnosis, Treatment, Symptoms, Patient, Cell, تشخيص، علاج، أعراض، فحص',
  },
];

export default function TranscribeHub({ 
  hardware, 
  config, 
  jobProgress, 
  lang, 
  onStartJob, 
  onCancelJob 
}) {
  const isAr = lang === 'ar';

  const [inputPath, setInputPath] = useState('');
  const [model, setModel] = useState(config?.model || 'turbo');
  const [language, setLanguage] = useState(config?.language || 'auto');
  const [device, setDevice] = useState(config?.device || 'auto');
  const [force, setForce] = useState(false);
  const [initialPrompt, setInitialPrompt] = useState(config?.initial_prompt || '');
  const [showPrompt, setShowPrompt] = useState(false);
  const [showTips, setShowTips] = useState(false);
  const [isScanning, setIsScanning] = useState(false);
  const [scanResult, setScanResult] = useState(null);
  const [scanError, setScanError] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [copiedLogs, setCopiedLogs] = useState(false);

  const isYouTubeInput = /^https?:\/\/(www\.)?(youtube\.com|youtu\.be)\//i.test(inputPath.trim());

  const handleCopyLogs = () => {
    const text = (jobProgress?.logs || []).join('\n');
    if (!text) return;
    navigator.clipboard.writeText(text);
    setCopiedLogs(true);
    setTimeout(() => setCopiedLogs(false), 1800);
  };

  useEffect(() => {
    if (config?.initial_prompt !== undefined && !initialPrompt) {
      setInitialPrompt(config.initial_prompt || '');
    }
    if (config?.model) setModel(config.model);
    if (config?.device) setDevice(config.device);
  }, [config]);

  const logEndRef = useRef(null);

  useEffect(() => {
    if (logEndRef.current) {
      logEndRef.current.scrollTop = logEndRef.current.scrollHeight;
    }
  }, [jobProgress?.logs]);

  const handleScan = async () => {
    if (!inputPath.trim()) return;
    setIsScanning(true);
    setScanError(null);
    try {
      const res = await fetch('/api/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: inputPath.trim(), recursive: true })
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to scan path');
      }
      const data = await res.json();
      setScanResult(data);
    } catch (e) {
      setScanError(e.message);
      setScanResult(null);
    } finally {
      setIsScanning(false);
    }
  };

  const handleStart = () => {
    if (!inputPath.trim()) return;
    onStartJob({
      path: inputPath.trim(),
      model,
      language: language === 'auto' ? null : language,
      device,
      force,
      initial_prompt: initialPrompt || undefined,
    });
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !isRunning && inputPath.trim()) {
      handleStart();
    }
  };

  // Drag and drop handlers
  const handleDragOver = (e) => {
    e.preventDefault();
    if (!isRunning) setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    if (isRunning) return;

    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const file = e.dataTransfer.files[0];
      if (file.path) {
        setInputPath(file.path);
      }
    } else {
      const text = e.dataTransfer.getData('text');
      if (text) {
        setInputPath(text.trim());
      }
    }
  };

  const isRunning = jobProgress?.active;
  const statusKey = jobProgress?.status || 'idle';
  const statusInfo = STATUS_CONFIG[statusKey] || STATUS_CONFIG.idle;

  return (
    <div className="space-y-4 animate-fadeIn">
      
      {/* ══ Top Control Bar ══ */}
      <div 
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`workbench-panel p-4 rounded-xl space-y-4 transition-all ${
          isDragging ? 'border-cyan-500 bg-cyan-950/20 ring-2 ring-cyan-500/30' : ''
        }`}
      >
        
        {/* Path Input & Actions */}
        <div className="space-y-2">
          <div className="flex flex-col sm:flex-row items-stretch gap-2">
            <div className="relative flex-1">
              <input
                type="text"
                dir="ltr"
                disabled={isRunning}
                value={inputPath}
                onChange={(e) => setInputPath(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={isAr ? 'مسار مجلد أو ملف، أو لينك يوتيوب (فيديو أو بلاي ليست)' : 'Folder or media path, or a YouTube link (video or playlist)'}
                aria-label={isAr ? 'مسار المجلد أو رابط يوتيوب' : 'Folder path or YouTube URL'}
                className={`w-full ps-9 ${inputPath ? 'pe-9' : 'pe-3'} py-2.5 rounded-lg bg-dark-950 border border-slate-800 text-white placeholder-slate-500 text-sm font-mono focus:outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500/25 transition-all disabled:opacity-50`}
              />
              {isYouTubeInput ? (
                <Youtube className="absolute start-3 top-3 w-4 h-4 text-rose-400 pointer-events-none" />
              ) : (
                <Folder className="absolute start-3 top-3 w-4 h-4 text-slate-500 pointer-events-none" />
              )}
              {inputPath && !isRunning && (
                <button
                  type="button"
                  onClick={() => { setInputPath(''); setScanError(null); }}
                  aria-label={isAr ? 'مسح المسار' : 'Clear path'}
                  className="absolute end-2.5 top-2.5 p-0.5 rounded text-slate-500 hover:text-white hover:bg-slate-800 transition-colors"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <button
              onClick={handleScan}
              disabled={isRunning || !inputPath.trim() || isScanning}
              className={`px-4 py-2.5 rounded-lg bg-dark-950 hover:bg-slate-800 text-slate-200 border border-slate-800 hover:border-slate-700 text-xs font-semibold flex items-center justify-center gap-2 whitespace-nowrap transition-all disabled:opacity-40 active:scale-[0.98] ${isAr ? 'font-sans' : 'font-mono'}`}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isScanning ? 'animate-spin text-cyan-400' : 'text-blue-400'}`} />
              <span>{isAr ? 'فحص الملفات' : 'Scan'}</span>
            </button>

            {/* Action Trigger */}
            {isRunning ? (
              <button
                onClick={onCancelJob}
                className={`px-5 py-2.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold flex items-center justify-center gap-2 shadow-lg shadow-rose-600/20 transition-all active:scale-[0.98] ${isAr ? 'font-sans' : 'font-mono'}`}
              >
                <Square className="w-3.5 h-3.5 fill-current" />
                <span>{isAr ? 'إيقاف' : 'Stop'}</span>
              </button>
            ) : (
              <button
                onClick={handleStart}
                disabled={!inputPath.trim()}
                className={`px-6 py-2.5 rounded-lg bg-gradient-to-r from-blue-600 to-cyan-600 hover:from-blue-500 hover:to-cyan-500 disabled:opacity-40 disabled:hover:from-blue-600 disabled:hover:to-cyan-600 text-white text-xs font-bold flex items-center justify-center gap-2 shadow-lg shadow-blue-600/25 transition-all active:scale-[0.98] ${isAr ? 'font-sans' : 'font-mono'}`}
              >
                <Play className="w-3.5 h-3.5 fill-current" />
                <span>{isAr ? 'بدء التحويل' : 'Start Transcription'}</span>
              </button>
            )}
          </div>

          {isDragging && (
            <div className="p-2 text-center text-xs text-cyan-400 font-mono flex items-center justify-center gap-2 animate-pulse">
              <UploadCloud className="w-4 h-4" />
              <span>{isAr ? 'أفلت المجلد أو الملف هنا الآن' : 'Drop folder or file here now'}</span>
            </div>
          )}
        </div>

        {scanError && (
          <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs font-mono flex items-center gap-2 animate-fadeIn">
            <AlertCircle className="w-4 h-4 flex-shrink-0" />
            <span>{scanError}</span>
            <button onClick={() => setScanError(null)} className="ml-auto p-0.5 hover:text-white">
              <X className="w-3 h-3" />
            </button>
          </div>
        )}

        {/* Dense Parameters Row */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 pt-3 border-t border-slate-800/60 text-xs">
          
          {/* Model */}
          <div>
            <label className="block text-[10px] text-slate-400 uppercase tracking-wider mb-1.5 font-semibold">
              {isAr ? 'النموذج' : 'Model'}
            </label>
            <select
              disabled={isRunning}
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="w-full px-2.5 py-2 rounded-lg bg-dark-950 border border-slate-800 text-slate-200 text-xs font-mono focus:outline-none focus:border-cyan-500 transition-colors disabled:opacity-50"
            >
              <option value="turbo">turbo ⚡ 10x realtime</option>
              <option value="large-v3">large-v3 🎯 max accuracy</option>
              <option value="medium">medium ⚖️ balanced</option>
              <option value="small">small ⚡ fast</option>
              <option value="base">base</option>
              <option value="tiny">tiny</option>
            </select>
          </div>

          {/* Language */}
          <div>
            <label className="block text-[10px] text-slate-500 uppercase tracking-wider mb-1.5 font-semibold">
              {isAr ? 'اللغة' : 'Language'}
            </label>
            <select
              disabled={isRunning}
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="w-full px-2.5 py-2 rounded-lg bg-dark-950 border border-slate-800 text-slate-200 text-xs focus:outline-none focus:border-blue-500 transition-colors disabled:opacity-50"
            >
              <option value="auto">Auto-Detect</option>
              <option value="ar">العربية (Arabic)</option>
              <option value="en">English</option>
              <option value="fr">Français</option>
              <option value="de">Deutsch</option>
              <option value="es">Español</option>
              <option value="tr">Türkçe</option>
            </select>
          </div>

          {/* Device */}
          <div>
            <label className="block text-[10px] text-slate-500 uppercase tracking-wider mb-1.5 font-semibold">
              {isAr ? 'الجهاز' : 'Device'}
            </label>
            <select
              disabled={isRunning}
              value={device}
              onChange={(e) => setDevice(e.target.value)}
              className="w-full px-2.5 py-2 rounded-lg bg-dark-950 border border-slate-800 text-slate-200 text-xs focus:outline-none focus:border-blue-500 transition-colors disabled:opacity-50"
            >
              <option value="auto">Auto (CUDA GPU)</option>
              <option value="cuda">CUDA GPU</option>
              <option value="cpu">CPU Only</option>
            </select>
          </div>

          {/* Force Reprocess */}
          <div className="flex items-end gap-2 pb-0.5">
            <label className="flex items-center gap-2 cursor-pointer select-none">
              <input
                type="checkbox"
                disabled={isRunning}
                checked={force}
                onChange={(e) => setForce(e.target.checked)}
                className="w-4 h-4 rounded text-cyan-500 bg-dark-950 border-slate-700 cursor-pointer"
              />
              <span className="text-slate-400 text-[11px]">
                {isAr ? 'إعادة معالجة الكل' : 'Force Redo'}
              </span>
            </label>
          </div>

          {/* Initial Prompt Toggle & Tips */}
          <div className="flex items-end gap-2 pb-0.5">
            <button
              onClick={() => setShowPrompt(v => !v)}
              className={`flex-1 flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] border transition-all ${
                showPrompt || initialPrompt
                  ? 'bg-cyan-500/10 border-cyan-500/30 text-cyan-400'
                  : 'bg-dark-950 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              <MessageSquare className="w-3 h-3" />
              <span>{isAr ? 'المصطلحات' : 'Prompt'}</span>
              {initialPrompt && <span className="w-1.5 h-1.5 rounded-full bg-cyan-400" />}
            </button>

            <button
              onClick={() => setShowTips(v => !v)}
              className="p-1.5 rounded-lg bg-dark-950 border border-slate-800 text-slate-400 hover:text-amber-400 transition-colors"
              title={isAr ? 'نصائح السرعة والدقة' : 'Speed & Accuracy Tips'}
            >
              <Info className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Expandable Initial Prompt Section with Preset Chips */}
        {showPrompt && (
          <div className="animate-fadeIn space-y-2 p-3 rounded-lg bg-dark-950/70 border border-slate-800/80">
            <div className="flex items-center justify-between">
              <label className="text-[10px] text-slate-400 uppercase tracking-wider font-semibold flex items-center gap-1.5">
                <Sparkles className="w-3 h-3 text-cyan-400" />
                <span>{isAr ? 'المصطلحات والسياق التوجيهي (يمنع الأخطاء الإملائية في الكلمات المتخصصة)' : 'Domain Glossary & Initial Prompt — guides spelling of technical terms'}</span>
              </label>
              <button
                type="button"
                onClick={() => setInitialPrompt('')}
                className="text-[10px] text-slate-500 hover:text-rose-400 transition-colors"
              >
                {isAr ? 'تفريغ' : 'Clear'}
              </button>
            </div>

            {/* Quick Preset Chips */}
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] text-slate-500 font-sans">{isAr ? 'قوالب جاهزة:' : 'Presets:'}</span>
              {PROMPT_PRESETS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  disabled={isRunning}
                  onClick={() => setInitialPrompt(preset.text)}
                  className="px-2 py-0.5 rounded text-[10px] font-sans bg-slate-900 hover:bg-cyan-500/20 hover:text-cyan-300 text-slate-300 border border-slate-800 transition-colors"
                >
                  {isAr ? preset.titleAr : preset.title}
                </button>
              ))}
            </div>

            <textarea
              rows={2}
              disabled={isRunning}
              value={initialPrompt}
              onChange={(e) => setInitialPrompt(e.target.value)}
              placeholder={isAr ? 'أدخل كلمات مفتاحية مثل: Cisco CCNA, Router, Switch, IP, VLAN, TCP, UDP...' : 'Enter keywords e.g. Cisco CCNA, Router, Switch, IP, VLAN, TCP, UDP...'}
              className="w-full px-3 py-2 rounded-lg bg-dark-900 border border-slate-800 text-white placeholder-slate-500 text-xs font-mono focus:outline-none focus:border-cyan-500 resize-none transition-all disabled:opacity-50"
            />
          </div>
        )}

        {/* Collapsible Tips Banner */}
        {showTips && (
          <div className="animate-fadeIn p-3.5 rounded-lg bg-amber-500/10 border border-amber-500/20 text-xs text-amber-200 space-y-2">
            <div className="flex items-center gap-2 font-bold text-amber-400">
              <Info className="w-4 h-4 flex-shrink-0" />
              <span>{isAr ? 'كيف تحصل على أسرع وأدق نتيجة لتحويل الفيديو؟' : 'How to get maximum speed and accuracy'}</span>
            </div>
            <ul className="text-[11px] text-amber-200/90 space-y-1 list-disc list-inside">
              <li>
                <strong>{isAr ? 'استخدم نموذج turbo:' : 'Use turbo model:'}</strong> {isAr ? 'يعمل بسرعة تتجاوز 10 أضعاف الوقت الفعلي على كرت الشاشة بدقة شبه مطابقة لـ Large-v3.' : 'Transcribes at 10x+ realtime on GPU with virtually identical accuracy to Large-v3.'}
              </li>
              <li>
                <strong>{isAr ? 'ضع المصطلحات في الـ Prompt:' : 'Use Initial Prompt:'}</strong> {isAr ? 'لكورسات الشبكات والبرمجة، اختيار قالب المصطلحات يوجه النموذج لكتابة (TCP, VLAN, Router) صحيحة بدلاً من الكلمات العامية.' : 'Supplying technical terms fixes misrecognized jargon (e.g. TCP, VLAN, Router).'}
              </li>
              <li>
                <strong>{isAr ? 'استئناف آمن 100%:' : 'Safe Resume:'}</strong> {isAr ? 'يمكنك إيقاف التحويل في أي ثانية؛ عند إعادة تشغيله يكمل من النقطة التي توقف عندها دون إعادة الفيديوهات السابقة.' : 'You can stop anytime; resuming continues right where it left off.'}
              </li>
            </ul>
          </div>
        )}
      </div>

      {/* ══ Main Grid: Queue + Engine Monitor ══ */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        
        {/* ── Media Queue Table (7 cols) ── */}
        <div className="lg:col-span-7 workbench-panel rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between pb-2.5 border-b border-slate-800/60 text-xs text-slate-400">
            <div className="flex items-center gap-2">
              {scanResult?.is_url ? (
                <Youtube className="w-4 h-4 text-rose-400" />
              ) : (
                <FileVideo className="w-4 h-4 text-cyan-400" />
              )}
              <span className={`font-semibold text-slate-200 ${isAr ? 'font-sans' : 'uppercase tracking-wider'}`}>
                {isAr ? 'ملفات الوسائط' : 'Media Files'}
              </span>
              {scanResult && (
                <span className={`px-1.5 py-0.5 rounded text-[10px] font-mono border ${
                  scanResult.is_url
                    ? 'bg-rose-500/10 text-rose-300 border-rose-500/25'
                    : 'bg-cyan-500/10 text-cyan-300 border-cyan-500/25'
                }`}>
                  {scanResult.is_url ? 'YOUTUBE' : 'LOCAL'}
                </span>
              )}
            </div>
            <span className="text-slate-400 text-[11px]" dir="ltr">
              {scanResult
                ? (scanResult.is_url
                    ? `${scanResult.count} videos • ${scanResult.total_duration || ''}`
                    : `${scanResult.count} files • ${scanResult.total_size_mb} MB`)
                : (isAr ? 'جاهز للفحص' : 'Ready to scan')}
            </span>
          </div>

          <div className="max-h-[420px] overflow-y-auto text-xs">
            {scanResult && scanResult.files?.length > 0 ? (
              <table className="w-full divide-y divide-slate-800/40">
                <thead className="sticky top-0 bg-dark-950/95 backdrop-blur-sm z-10">
                  <tr className={`text-[10px] text-slate-500 ${isAr ? 'font-sans' : 'uppercase font-mono'}`}>
                    <th className="py-2 text-start w-8">#</th>
                    <th className="py-2 text-start">{isAr ? 'اسم الملف' : 'File Name'}</th>
                    <th className="py-2 text-end w-24">
                      {scanResult.is_url ? (isAr ? 'المدة' : 'Duration') : (isAr ? 'الحجم' : 'Size')}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/30 text-slate-300">
                  {scanResult.files.map((file, idx) => (
                    <tr key={idx} className="workbench-row-hover">
                      <td className="py-2 text-start text-slate-500 text-[11px] font-mono">{idx + 1}</td>
                      <td className="py-2 text-start truncate max-w-[320px] text-slate-200 font-mono text-[11.5px]" title={file.relative_path}>
                        {file.relative_path}
                      </td>
                      <td dir="ltr" className="py-2 text-end text-slate-400 text-[11px] font-mono whitespace-nowrap">
                        {scanResult.is_url ? (file.duration || '—') : `${file.size_mb} MB`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="flex flex-col items-center justify-center py-16 text-slate-500 text-xs space-y-3">
                <Folder className="w-10 h-10 text-slate-700" strokeWidth={1} />
                <p className="text-center max-w-xs leading-relaxed">
                  {isAr
                    ? 'أدخل مسار مجلد أو رابط يوتيوب واضغط "فحص الملفات" لمعاينة قائمة الفيديوهات.'
                    : 'Enter a folder path or YouTube URL above and click "Scan" to preview media files.'}
                </p>
              </div>
            )}
          </div>
        </div>

        {/* ── Live Engine Monitor (5 cols) ── */}
        <div className="lg:col-span-5 space-y-4">
          
          {/* Status + Progress Card */}
          <div className="workbench-panel p-4 rounded-xl space-y-4">
            {/* Status Header */}
            <div className="flex items-center justify-between text-xs pb-2.5 border-b border-slate-800/60">
              <div className="flex items-center gap-2">
                <span className={`text-base ${statusInfo.color}`}>{statusInfo.icon}</span>
                <span className="text-slate-200 font-semibold">
                  {isAr ? statusInfo.labelAr : statusInfo.label}
                </span>
              </div>
              <span dir="ltr" className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono font-semibold border ${statusInfo.bg}`}>
                {statusKey.toUpperCase()}
              </span>
            </div>

            {/* Total Progress */}
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">{isAr ? 'التقدم الكلي' : 'Overall Progress'}</span>
                <span className="font-bold text-white text-sm">{jobProgress?.total_percent || 0}%</span>
              </div>
              <div className="w-full h-2.5 bg-dark-950 rounded-full overflow-hidden border border-slate-800/60">
                <div 
                  className={`h-full rounded-full transition-all duration-500 ease-out ${
                    isRunning && statusKey === 'transcribing' ? 'progress-bar-animated' : 'bg-blue-500'
                  }`}
                  style={{ width: `${Math.min(100, Math.max(0, jobProgress?.total_percent || 0))}%` }}
                />
              </div>
            </div>

            {/* Current File Progress */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-[11px]">
                <span className="text-slate-400 truncate max-w-[65%]" title={jobProgress?.current_file || ''}>
                  {jobProgress?.current_file
                    ? jobProgress.current_file.split(/[/\\]/).pop()
                    : (isAr ? 'في انتظار...' : 'Waiting...')}
                </span>
                <span className="text-emerald-400 font-semibold">
                  {jobProgress?.chunk_total > 0
                    ? `Chunk ${jobProgress.chunk_curr}/${jobProgress.chunk_total}`
                    : `${jobProgress?.file_percent || 0}%`}
                </span>
              </div>
              <div className="w-full h-1.5 bg-dark-950 rounded-full overflow-hidden border border-slate-800/60">
                <div 
                  className="h-full bg-emerald-400 rounded-full transition-all duration-300 ease-out"
                  style={{ width: `${Math.min(100, Math.max(0, jobProgress?.file_percent || 0))}%` }}
                />
              </div>
            </div>

            {/* Metrics Row */}
            <div className="grid grid-cols-4 gap-2 text-[11px]">
              <div className="p-2 rounded-lg bg-dark-950 border border-slate-800/60 text-center">
                <span className="text-slate-500 block text-[9px] uppercase mb-0.5">{isAr ? 'السرعة' : 'Speed'}</span>
                <span className="font-bold text-emerald-400">{jobProgress?.speed || '—'}</span>
              </div>
              <div className="p-2 rounded-lg bg-dark-950 border border-slate-800/60 text-center">
                <span className="text-slate-500 block text-[9px] uppercase mb-0.5">{isAr ? 'مكتمل' : 'Done'}</span>
                <span className="font-bold text-slate-200">
                  {jobProgress?.files_completed || 0}/{jobProgress?.total_files || 0}
                </span>
              </div>
              <div className="p-2 rounded-lg bg-dark-950 border border-slate-800/60 text-center">
                <span className="text-slate-500 block text-[9px] uppercase mb-0.5">{isAr ? 'الوقت' : 'Elapsed'}</span>
                <span className="font-bold text-blue-400">{formatElapsed(jobProgress?.elapsed_seconds)}</span>
              </div>
              <div className="p-2 rounded-lg bg-dark-950 border border-slate-800/60 text-center">
                <span className="text-slate-500 block text-[9px] uppercase mb-0.5">{isAr ? 'المتبقي' : 'ETA'}</span>
                <span className={`font-bold ${jobProgress?.eta_seconds > 0 ? 'text-amber-400' : 'text-slate-500'}`}>
                  {formatEta(jobProgress?.eta_seconds)}
                </span>
              </div>
            </div>
          </div>

          {/* Realtime Log Console */}
          <div className="workbench-panel p-3 rounded-xl space-y-2">
            <div className="flex items-center justify-between text-[11px] text-slate-400 pb-1.5 border-b border-slate-800/60">
              <div className="flex items-center gap-1.5">
                <Terminal className="w-3.5 h-3.5 text-cyan-400" />
                <span className="font-semibold text-slate-300">{isAr ? 'سجل العمليات' : 'Live Output'}</span>
              </div>
              <div className="flex items-center gap-2">
                {isRunning && (
                  <div dir="ltr" className="flex items-center gap-1.5 px-1.5 py-0.5 rounded-full bg-cyan-500/10 border border-cyan-500/25">
                    <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-dotBlink" />
                    <span className="text-[9px] font-mono font-bold text-cyan-300">LIVE</span>
                  </div>
                )}
                {jobProgress?.logs?.length > 0 && (
                  <button
                    type="button"
                    onClick={handleCopyLogs}
                    title={isAr ? 'نسخ السجل' : 'Copy logs'}
                    aria-label={isAr ? 'نسخ السجل' : 'Copy logs'}
                    className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-cyan-300 transition-colors"
                  >
                    {copiedLogs ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                  </button>
                )}
              </div>
            </div>

            <div 
              ref={logEndRef}
              dir="ltr"
              className="h-48 overflow-y-auto text-[11px] text-left text-slate-300 space-y-0.5 p-2.5 rounded-lg bg-dark-950 border border-slate-800/60 select-text font-mono"
            >
              {jobProgress?.logs && jobProgress.logs.length > 0 ? (
                jobProgress.logs.map((log, idx) => (
                  <div key={idx} className="log-line leading-relaxed break-words">
                    {renderLogLine(log)}
                  </div>
                ))
              ) : (
                <div className="flex flex-col items-center justify-center h-full text-slate-600 text-xs font-sans space-y-2">
                  <Terminal className="w-6 h-6 text-slate-700" strokeWidth={1} />
                  <span>{isAr ? 'السجل فارغ — ابدأ عملية لمشاهدة الأحداث' : 'Waiting for output...'}</span>
                </div>
              )}
            </div>
          </div>

        </div>

      </div>

    </div>
  );
}
