import React, { useState, useEffect } from 'react';
import { X, Save, Sliders, CheckCircle2 } from 'lucide-react';

export default function SettingsModal({ isOpen, onClose, config, onSaveConfig, lang }) {
  const isAr = lang === 'ar';

  const [formData, setFormData] = useState(config || {});
  const [savedSuccess, setSavedSuccess] = useState(false);

  useEffect(() => {
    if (config) {
      setFormData(config);
    }
  }, [config]);

  if (!isOpen) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    await onSaveConfig(formData);
    setSavedSuccess(true);
    setTimeout(() => {
      setSavedSuccess(false);
      onClose();
    }, 1200);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-md animate-fadeIn">
      <div className="w-full max-w-xl glass-panel rounded-2xl border border-slate-700/80 shadow-2xl shadow-black/50 p-6 space-y-5 overflow-hidden">
        
        {/* Header */}
        <div className="flex items-center justify-between pb-3 border-b border-slate-800">
          <div className="flex items-center gap-2 text-cyan-400">
            <Sliders className="w-5 h-5" />
            <h3 className="text-base font-bold text-white">{isAr ? 'إعدادات النظام المتقدمة' : 'Advanced Transcriber Settings'}</h3>
          </div>
          <button onClick={onClose} aria-label={isAr ? 'إغلاق' : 'Close'} className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Form Fields */}
        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          
          <div className="grid grid-cols-2 gap-4">
            {/* Beam Size */}
            <div>
              <label className="block text-slate-400 mb-1 font-medium">{isAr ? 'حجم شعاع البحث (Beam Size)' : 'Beam Size'}</label>
              <input
                type="number"
                min="1"
                max="5"
                value={formData.beam_size ?? 1}
                onChange={(e) => setFormData({ ...formData, beam_size: parseInt(e.target.value) || 1 })}
                className="w-full px-3 py-2 rounded-xl bg-dark-900 border border-slate-700 text-white font-mono"
              />
              <span className="text-[10px] text-slate-500 mt-0.5 block">{isAr ? '1 = الأسرع (Greedy Search)' : '1 = Fastest (Greedy)'}</span>
            </div>

            {/* Batch Size */}
            <div>
              <label className="block text-slate-400 mb-1 font-medium">{isAr ? 'حجم الدفعة (Batch Size)' : 'Batch Size'}</label>
              <input
                type="number"
                min="1"
                max="32"
                value={formData.batch_size ?? 8}
                onChange={(e) => setFormData({ ...formData, batch_size: parseInt(e.target.value) || 8 })}
                className="w-full px-3 py-2 rounded-xl bg-dark-900 border border-slate-700 text-white font-mono"
              />
              <span className="text-[10px] text-slate-500 mt-0.5 block">{isAr ? '8 أو 16 لكرت الشاشة' : '8 or 16 for GPU'}</span>
            </div>

            {/* Chunk Minutes */}
            <div>
              <label className="block text-slate-400 mb-1 font-medium">{isAr ? 'مدة المقطع بالدقائق (Chunk Minutes)' : 'Chunk Minutes'}</label>
              <input
                type="number"
                step="1"
                min="5"
                max="60"
                value={formData.chunk_minutes ?? 20.0}
                onChange={(e) => setFormData({ ...formData, chunk_minutes: parseFloat(e.target.value) || 20.0 })}
                className="w-full px-3 py-2 rounded-xl bg-dark-900 border border-slate-700 text-white font-mono"
              />
            </div>

            {/* Chunk Overlap Seconds */}
            <div>
              <label className="block text-slate-400 mb-1 font-medium">{isAr ? 'التداخل بالثواني (Overlap Seconds)' : 'Overlap Seconds'}</label>
              <input
                type="number"
                step="1"
                min="2"
                max="30"
                value={formData.chunk_overlap_seconds ?? 10.0}
                onChange={(e) => setFormData({ ...formData, chunk_overlap_seconds: parseFloat(e.target.value) || 10.0 })}
                className="w-full px-3 py-2 rounded-xl bg-dark-900 border border-slate-700 text-white font-mono"
              />
            </div>
          </div>

          {/* VAD Filter Switch */}
          <div className="flex items-center justify-between p-3 rounded-xl bg-dark-900/80 border border-slate-800">
            <div>
              <span className="font-semibold text-slate-200 block">{isAr ? 'تصفية الصمت التلقائية (VAD Filter)' : 'Voice Activity Detection (VAD)'}</span>
              <span className="text-[11px] text-slate-400">{isAr ? 'يتجاوز فترات الصمت لتسريع التحويل وتقليل استهلاك الموارد' : 'Skip silent audio segments to accelerate transcription'}</span>
            </div>
            <input
              type="checkbox"
              checked={formData.vad_filter ?? true}
              onChange={(e) => setFormData({ ...formData, vad_filter: e.target.checked })}
              className="w-5 h-5 rounded text-cyan-500 bg-slate-900 border-slate-700 cursor-pointer"
            />
          </div>

          {/* Output Formats */}
          <div className="p-3 rounded-xl bg-dark-900/80 border border-slate-800 space-y-2">
            <span className="font-semibold text-slate-200 block">{isAr ? 'صيغ الملفات الناتجة افتراضياً' : 'Default Export Formats'}</span>
            <div className="grid grid-cols-2 gap-3 text-slate-300">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={formData.create_txt ?? true}
                  onChange={(e) => setFormData({ ...formData, create_txt: e.target.checked })}
                  className="rounded text-cyan-500"
                />
                <span>نص عادي (TXT)</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={formData.create_srt ?? true}
                  onChange={(e) => setFormData({ ...formData, create_srt: e.target.checked })}
                  className="rounded text-cyan-500"
                />
                <span>ترجمة فيديو (SRT)</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={formData.create_vtt ?? true}
                  onChange={(e) => setFormData({ ...formData, create_vtt: e.target.checked })}
                  className="rounded text-cyan-500"
                />
                <span>ترجمة ويب (VTT)</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={formData.create_json ?? true}
                  onChange={(e) => setFormData({ ...formData, create_json: e.target.checked })}
                  className="rounded text-cyan-500"
                />
                <span>بيانات كاملة (JSON)</span>
              </label>
            </div>
          </div>

          {/* Action Buttons */}
          <div className="flex items-center justify-end gap-3 pt-3 border-t border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl bg-dark-900 hover:bg-slate-800 text-slate-300 text-xs font-semibold"
            >
              {isAr ? 'إلغاء' : 'Cancel'}
            </button>
            <button
              type="submit"
              className="flex items-center gap-1.5 px-5 py-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-xs font-semibold shadow-md shadow-cyan-500/20"
            >
              {savedSuccess ? <CheckCircle2 className="w-4 h-4 text-white" /> : <Save className="w-4 h-4" />}
              <span>{savedSuccess ? (isAr ? 'تم الحفظ!' : 'Saved!') : (isAr ? 'حفظ التغييرات' : 'Save Changes')}</span>
            </button>
          </div>

        </form>

      </div>
    </div>
  );
}
