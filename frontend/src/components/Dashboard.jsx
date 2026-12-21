import React from 'react';
import { Cpu, HardDrive, Sparkles, FolderCheck, CheckCircle2, PlayCircle, Zap, ShieldCheck, ArrowUpRight, Clock } from 'lucide-react';

export default function Dashboard({ hardware, stats, transcripts, lang, onStartNew, onOpenStudio }) {
  const isAr = lang === 'ar';

  const totalFolders = transcripts?.length || 0;
  const totalFiles = transcripts?.reduce((acc, t) => acc + (t.file_count || 0), 0) || 0;

  return (
    <div className="space-y-8 animate-fadeIn">
      {/* Hero Welcome Banner */}
      <div className="relative overflow-hidden rounded-2xl glass-panel p-6 sm:p-8 border border-slate-800">
        <div className="absolute top-0 right-0 -mr-16 -mt-16 w-64 h-64 bg-cyan-500/10 rounded-full blur-3xl pointer-events-none"></div>
        <div className="absolute bottom-0 left-0 -ml-16 -mb-16 w-64 h-64 bg-blue-600/10 rounded-full blur-3xl pointer-events-none"></div>

        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-2 max-w-2xl">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-cyan-500/10 border border-cyan-500/20 text-xs font-semibold text-cyan-400">
              <Sparkles className="w-3.5 h-3.5" />
              <span>{isAr ? 'محرك Faster-Whisper فائق التسريع' : 'Powered by Faster-Whisper GPU Engine'}</span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-white font-sans">
              {isAr ? 'مركز تحويل الصوت والفيديو الذكي' : 'VideoTranscriber Pro Studio'}
            </h1>
            <p className="text-sm sm:text-base text-slate-400 leading-relaxed">
              {isAr
                ? 'تحويل فائق السرعة والدقة لمحاضراتك وملفاتك الصوتية محلياً 100% مع تقسيم ذكي وحفظ تلقائي للنقاط المنجزة ودعم كامل للغة العربية.'
                : 'Blazing fast, 100% private local speech recognition with automated chunking, checkpointing, and instant export to TXT, SRT, VTT, and JSON.'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              onClick={onStartNew}
              className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white font-semibold text-sm shadow-lg shadow-cyan-500/25 transition-all transform hover:-translate-y-0.5"
            >
              <Zap className="w-4 h-4" />
              <span>{isAr ? 'بدء تحويل جديد' : 'New Transcription'}</span>
            </button>
            <button
              onClick={onOpenStudio}
              className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-dark-900 hover:bg-slate-800 text-slate-200 border border-slate-700 font-medium text-sm transition-all"
            >
              <FolderCheck className="w-4 h-4 text-cyan-400" />
              <span>{isAr ? 'تصفح النصوص المكتملة' : 'View Transcripts'}</span>
            </button>
          </div>
        </div>
      </div>

      {/* Metrics Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Metric 1: Processing Engine */}
        <div className="glass-panel p-5 rounded-xl border border-slate-800/80 glass-panel-hover">
          <div className="flex items-center justify-between text-slate-400 mb-3">
            <span className="text-xs font-medium uppercase tracking-wider">{isAr ? 'وحدة المعالجة' : 'Compute Device'}</span>
            <Cpu className="w-5 h-5 text-cyan-400" />
          </div>
          <div className="text-xl font-bold text-white truncate">
            {hardware?.cuda_available ? (hardware.device_name || 'CUDA GPU') : 'CPU'}
          </div>
          <p className="text-xs text-slate-400 mt-1 flex items-center gap-1">
            <span className={`w-2 h-2 rounded-full ${hardware?.cuda_available ? 'bg-emerald-400' : 'bg-amber-400'}`}></span>
            {hardware?.cuda_available ? (isAr ? 'تسريع العتاد مفعل' : 'GPU Hardware Acceleration Active') : (isAr ? 'المعالجة عبر المعالج الرئيسي' : 'Running on CPU')}
          </p>
        </div>

        {/* Metric 2: VRAM / RAM */}
        <div className="glass-panel p-5 rounded-xl border border-slate-800/80 glass-panel-hover">
          <div className="flex items-center justify-between text-slate-400 mb-3">
            <span className="text-xs font-medium uppercase tracking-wider">{isAr ? 'الذاكرة المتوفرة' : 'Memory / VRAM'}</span>
            <HardDrive className="w-5 h-5 text-blue-400" />
          </div>
          <div className="text-xl font-bold text-white" dir="ltr">
            {hardware?.vram_gb ? `${hardware.vram_gb} GB VRAM` : (hardware?.ram_gb ? `${hardware.ram_gb} GB RAM` : 'N/A')}
          </div>
          <p className="text-xs text-slate-400 mt-1">
            {isAr ? 'كافية للموديلات الكبيرة (Turbo / Large-v3)' : 'Optimal for Turbo / Large-v3 models'}
          </p>
        </div>

        {/* Metric 3: Total Completed Folders */}
        <div className="glass-panel p-5 rounded-xl border border-slate-800/80 glass-panel-hover">
          <div className="flex items-center justify-between text-slate-400 mb-3">
            <span className="text-xs font-medium uppercase tracking-wider">{isAr ? 'المجلدات المكتملة' : 'Completed Runs'}</span>
            <FolderCheck className="w-5 h-5 text-indigo-400" />
          </div>
          <div className="text-xl font-bold text-white">{totalFolders}</div>
          <p className="text-xs text-slate-400 mt-1">
            {isAr ? `إجمالي ${totalFiles} ملف نصي وترجمة` : `Total ${totalFiles} exported files`}
          </p>
        </div>

        {/* Metric 4: Privacy & State */}
        <div className="glass-panel p-5 rounded-xl border border-slate-800/80 glass-panel-hover">
          <div className="flex items-center justify-between text-slate-400 mb-3">
            <span className="text-xs font-medium uppercase tracking-wider">{isAr ? 'الخصوصية والاستئناف' : 'Privacy & State'}</span>
            <ShieldCheck className="w-5 h-5 text-emerald-400" />
          </div>
          <div className="text-xl font-bold text-emerald-400 flex items-center gap-1.5">
            <CheckCircle2 className="w-5 h-5" />
            <span dir="ltr">100% Local</span>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            {isAr ? 'قاعدة بيانات SQLite تحفظ التقدم دائماً' : 'Zero data leakage, SQLite WAL state'}
          </p>
        </div>
      </div>

      {/* Hardware Detailed Specs & Recommendations */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        
        {/* Left 2 Cols: Hardware Telemetry */}
        <div className="lg:col-span-2 glass-panel p-6 rounded-2xl border border-slate-800 space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-slate-800">
            <div className="flex items-center gap-2">
              <Cpu className="w-5 h-5 text-cyan-400" />
              <h2 className="text-base font-bold text-white">{isAr ? 'مواصفات عتاد الجهاز المكتشفة' : 'Hardware Specifications'}</h2>
            </div>
            <span dir="ltr" className="text-xs px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-300 border border-emerald-500/25 font-mono">
              {hardware?.cuda_available ? 'CUDA Ready (1 GPU)' : (hardware?.cuda_version || 'CPU Mode')}
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 text-sm">
            <div className="p-3 rounded-lg bg-dark-900/60 border border-slate-800/60">
              <span className="text-xs text-slate-400 block mb-1">{isAr ? 'اسم كرت الشاشة' : 'GPU Model'}</span>
              <span dir="ltr" className="font-semibold text-slate-200 inline-block">{hardware?.device_name || 'CPU only'}</span>
            </div>
            <div className="p-3 rounded-lg bg-dark-900/60 border border-slate-800/60">
              <span className="text-xs text-slate-400 block mb-1">{isAr ? 'أنوية المعالج' : 'CPU Cores'}</span>
              <span dir="ltr" className="font-semibold text-slate-200 inline-block">{hardware?.cpu_count || 4} Threads</span>
            </div>
            <div className="p-3 rounded-lg bg-dark-900/60 border border-slate-800/60">
              <span className="text-xs text-slate-400 block mb-1">{isAr ? 'ذاكرة RAM النظام' : 'System RAM'}</span>
              <span dir="ltr" className="font-semibold text-slate-200 inline-block">{hardware?.ram_gb ? `${hardware.ram_gb} GB` : 'Available'}</span>
            </div>
            <div className="p-3 rounded-lg bg-dark-900/60 border border-slate-800/60">
              <span className="text-xs text-slate-400 block mb-1">{isAr ? 'دقة الحساب المفضلة' : 'Optimal Precision'}</span>
              <span className="font-semibold text-cyan-400">{hardware?.cuda_available ? 'float16 / int8_float16' : 'int8 (CPU)'}</span>
            </div>
            <div className="p-3 rounded-lg bg-dark-900/60 border border-slate-800/60 sm:col-span-2">
              <span className="text-xs text-slate-400 block mb-1">{isAr ? 'الموديلات المدعومة بسرعات عالية' : 'Supported Whisper Models'}</span>
              <div className="flex flex-wrap gap-1 mt-1">
                {hardware?.available_models?.map(m => (
                  <span key={m} className="px-2 py-0.5 rounded text-xs bg-slate-800 text-slate-300 font-mono">
                    {m}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Right Col: Quick Tips & Info */}
        <div className="glass-panel p-6 rounded-2xl border border-slate-800 space-y-4 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 pb-3 border-b border-slate-800 text-amber-400">
              <Sparkles className="w-5 h-5" />
              <h3 className="text-base font-bold text-white">{isAr ? 'نصائح لأفضل أداء' : 'Pro Tips'}</h3>
            </div>
            <ul className="text-xs text-slate-300 space-y-2.5 mt-3">
              <li className="flex items-start gap-2">
                <span className="text-cyan-400 font-bold">•</span>
                <span>{isAr ? 'موديل turbo يقدم أسرع أداء (8x إلى 15x Realtime) مع دقة ممتازة للعربية والإنجليزية.' : 'Use "turbo" for the best balance of ultra-fast inference and high accuracy.'}</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="text-cyan-400 font-bold">•</span>
                <span>{isAr ? 'خاصية VAD Filter تتجاهل فترات الصمت لتسريع التحويل بنسبة تفوق 30%.' : 'VAD filter automatically strips long silences, speeding up transcription by up to 35%.'}</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="text-cyan-400 font-bold">•</span>
                <span>{isAr ? 'يمكنك إيقاف التحويل في أي وقت دون خسارة ما تم إنجازه، وسيكمل تلقائياً عند التشغيل مجدداً.' : 'Interrupted runs can be resumed anytime without duplicating work.'}</span>
              </li>
            </ul>
          </div>

          <button
            onClick={onStartNew}
            className="w-full mt-4 flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-dark-900 hover:bg-slate-800 border border-slate-700 text-cyan-400 text-xs font-semibold transition-colors"
          >
            <span>{isAr ? 'الذهاب لمركز التحويل' : 'Launch Transcribe Hub'}</span>
            <ArrowUpRight className="w-4 h-4" />
          </button>
        </div>

      </div>

      {/* Recent Transcripts Quick List */}
      <div className="glass-panel p-6 rounded-2xl border border-slate-800 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Clock className="w-5 h-5 text-indigo-400" />
            <h2 className="text-base font-bold text-white">{isAr ? 'آخر المجلدات والملفات المكتملة' : 'Recent Completed Transcripts'}</h2>
          </div>
          <button
            onClick={onOpenStudio}
            className="text-xs text-cyan-400 hover:text-cyan-300 font-medium flex items-center gap-1"
          >
            <span>{isAr ? 'عرض الكل في الاستوديو' : 'View All in Studio'}</span>
            <ArrowUpRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {transcripts && transcripts.length > 0 ? (
          <div className="divide-y divide-slate-800/60">
            {transcripts.slice(0, 5).map((t, idx) => (
              <div key={idx} className="py-3 flex items-center justify-between hover:bg-slate-800/20 px-2 rounded-lg transition-colors">
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-lg bg-slate-800 flex items-center justify-center text-cyan-400">
                    <FolderCheck className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="text-sm font-semibold text-slate-200">{t.folder_name}</div>
                    <div className="text-xs text-slate-400 flex items-center gap-3 mt-0.5">
                      <span>{t.file_count} {isAr ? 'ملفات' : 'files'}</span>
                      {t.has_master && (
                        <span className="text-emerald-400 font-medium">✓ Master Transcript</span>
                      )}
                      <span dir="ltr">{t.modified}</span>
                    </div>
                  </div>
                </div>

                <button
                  onClick={() => onOpenStudio(t.folder_name)}
                  className="text-xs px-3 py-1.5 rounded-lg bg-slate-800/80 hover:bg-cyan-500/20 hover:text-cyan-300 text-slate-300 font-medium border border-slate-700 hover:border-cyan-500/40 transition-colors"
                >
                  {isAr ? 'فتح' : 'Open'}
                </button>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-center py-8 text-slate-500 text-sm">
            {isAr ? 'لم يتم إجراء أي تحويل حتى الآن. اضغط على "بدء تحويل جديد" في الأعلى للبدء!' : 'No transcripts found yet. Click "New Transcription" above to get started!'}
          </div>
        )}
      </div>

    </div>
  );
}
