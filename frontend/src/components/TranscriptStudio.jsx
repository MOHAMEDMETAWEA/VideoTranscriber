import React, { useState, useEffect, useRef } from 'react';
import { 
  FileText, Download, Search, Copy, Check, Folder, 
  Clock, Play, Edit3, Save, RotateCcw, Sparkles, Filter, 
  ChevronRight, CheckCircle2, SlidersHorizontal, Replace, X, ChevronDown
} from 'lucide-react';
import MediaPlayerBar from './MediaPlayerBar';

export default function TranscriptStudio({ transcripts, initialFolder = '', lang }) {
  const isAr = lang === 'ar';

  const [selectedFolder, setSelectedFolder] = useState(initialFolder || transcripts?.[0]?.folder_name || '');
  const [selectedFileRel, setSelectedFileRel] = useState('');
  const [transcriptData, setTranscriptData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [copied, setCopied] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [editedSegments, setEditedSegments] = useState([]);
  const [isSaving, setIsSaving] = useState(false);
  const [saveToast, setSaveToast] = useState(false);

  // Find & Replace
  const [showReplace, setShowReplace] = useState(false);
  const [findText, setFindText] = useState('');
  const [replaceText, setReplaceText] = useState('');
  const [replaceCount, setReplaceCount] = useState(null);

  // Export Dropdown
  const [isExportOpen, setIsExportOpen] = useState(false);
  const exportRef = useRef(null);

  // Audio Playback Sync
  const [currentTime, setCurrentTime] = useState(0);
  const [mediaDuration, setMediaDuration] = useState(0);

  const activeSegmentRef = useRef(null);

  // Close export dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e) => {
      if (exportRef.current && !exportRef.current.contains(e.target)) {
        setIsExportOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Sync when Dashboard opens a specific folder
  useEffect(() => {
    if (initialFolder && initialFolder !== selectedFolder) {
      setSelectedFolder(initialFolder);
      setSelectedFileRel('');
    }
  }, [initialFolder]);

  // Select initial folder
  useEffect(() => {
    if (!selectedFolder && transcripts && transcripts.length > 0) {
      setSelectedFolder(transcripts[0].folder_name);
    }
  }, [transcripts]);

  // Fetch transcript data
  useEffect(() => {
    if (!selectedFolder) return;
    setLoading(true);
    const url = `/api/transcripts/${encodeURIComponent(selectedFolder)}/view${selectedFileRel ? `?rel_path=${encodeURIComponent(selectedFileRel)}` : ''}`;
    fetch(url)
      .then(res => {
        if (!res.ok) throw new Error('Failed to fetch transcript');
        return res.json();
      })
      .then(data => {
        setTranscriptData(data);
        setEditedSegments(data.segments || []);
        setMediaDuration(data.duration || 0);
        setLoading(false);
        setReplaceCount(null);
      })
      .catch(err => {
        console.error(err);
        setTranscriptData(null);
        setLoading(false);
      });
  }, [selectedFolder, selectedFileRel]);

  const currentFolderObj = transcripts?.find(t => t.folder_name === selectedFolder);

  // Auto-scroll active segment into view when playing audio
  useEffect(() => {
    if (activeSegmentRef.current) {
      activeSegmentRef.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [Math.floor(currentTime)]);

  const handleCopyText = () => {
    const textToCopy = transcriptData?.raw_text || transcriptData?.text || '';
    if (textToCopy) {
      navigator.clipboard.writeText(textToCopy);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleDownload = (formatType) => {
    if (!selectedFolder) return;
    setIsExportOpen(false);
    const url = `/api/transcripts/${encodeURIComponent(selectedFolder)}/file/${formatType}${selectedFileRel ? `?rel_path=${encodeURIComponent(selectedFileRel)}` : ''}`;
    window.open(url, '_blank');
  };

  const handleSegmentTextChange = (index, newText) => {
    const updated = [...editedSegments];
    updated[index] = { ...updated[index], text: newText };
    setEditedSegments(updated);
  };

  // Find and Replace All
  const handleReplaceAll = () => {
    if (!findText.trim()) return;
    let count = 0;
    const regex = new RegExp(findText.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
    const updated = editedSegments.map(seg => {
      const matches = seg.text.match(regex);
      if (matches) {
        count += matches.length;
        return { ...seg, text: seg.text.replace(regex, replaceText) };
      }
      return seg;
    });

    setEditedSegments(updated);
    setReplaceCount(count);
    setIsEditing(true);
  };

  const handleSaveEdits = async () => {
    if (!selectedFolder) return;
    setIsSaving(true);
    try {
      const res = await fetch(`/api/transcripts/${encodeURIComponent(selectedFolder)}/edit`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          rel_path: selectedFileRel,
          segments: editedSegments,
        })
      });
      if (res.ok) {
        setSaveToast(true);
        setIsEditing(false);
        setTimeout(() => setSaveToast(false), 2500);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setIsSaving(false);
    }
  };

  const formatSec = (seconds) => {
    if (!seconds && seconds !== 0) return '00:00:00';
    const hrs = Math.floor(seconds / 3600);
    const mins = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);
    return `${hrs.toString().padStart(2, '0')}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  };

  const currentSegmentsList = isEditing ? editedSegments : (transcriptData?.segments || []);
  const filteredSegments = currentSegmentsList
    .map((seg, origIdx) => ({ seg, origIdx }))
    .filter(({ seg }) => {
      if (!searchQuery.trim()) return true;
      return seg.text.toLowerCase().includes(searchQuery.toLowerCase());
    });

  // Highlight search keywords
  const renderHighlightedText = (text) => {
    if (!searchQuery.trim()) return text;
    const parts = text.split(new RegExp(`(${searchQuery.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi'));
    return parts.map((part, i) => 
      part.toLowerCase() === searchQuery.toLowerCase() ? (
        <mark key={i} className="bg-amber-400/30 text-amber-200 px-0.5 rounded font-semibold">{part}</mark>
      ) : part
    );
  };

  return (
    <div className="space-y-4 animate-fadeIn">
      
      {/* Top Media Player Bar (if active video path exists) */}
      {transcriptData?.video_path && (
        <MediaPlayerBar
          mediaPath={transcriptData.video_path}
          title={transcriptData.title}
          currentTime={currentTime}
          setCurrentTime={setCurrentTime}
          duration={mediaDuration}
          setDuration={setMediaDuration}
          lang={lang}
        />
      )}

      {/* Main Studio Split Pane */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        
        {/* Left Pane: Directory & Playlist (4 cols) */}
        <div className="lg:col-span-4 space-y-3">
          
          {/* Workspace Folders */}
          <div className="workbench-panel p-3 rounded-xl space-y-2">
            <div className="flex items-center justify-between text-xs text-slate-400 font-semibold uppercase tracking-wider">
              <span>{isAr ? 'مجلدات المعالجة (Runs)' : 'Transcribed Folders'}</span>
              <span className="font-mono text-[10px] text-slate-500">{transcripts?.length || 0}</span>
            </div>
            <select
              value={selectedFolder}
              onChange={(e) => {
                setSelectedFolder(e.target.value);
                setSelectedFileRel('');
              }}
              className="w-full px-2.5 py-2 rounded-lg bg-dark-950 border border-slate-800 text-slate-200 text-xs font-mono focus:outline-none focus:border-blue-500"
            >
              {transcripts?.map((t, idx) => (
                <option key={idx} value={t.folder_name}>
                  {t.folder_name}
                </option>
              ))}
            </select>
          </div>

          {/* Files List in Selected Folder */}
          <div className="workbench-panel p-3 rounded-xl space-y-2">
            <div className="flex items-center justify-between text-xs text-slate-400 font-semibold pb-1 border-b border-slate-800/80">
              <span className={isAr ? 'font-sans' : 'uppercase tracking-wider'}>{isAr ? 'الملفات المكتملة' : 'Media Playlist'}</span>
              <span dir="ltr" className="text-[10px] text-slate-500 font-mono">
                {currentFolderObj?.files?.filter(f => f.format === 'json')?.length || 0} {isAr ? 'ملف' : 'items'}
              </span>
            </div>

            <div className="max-h-[500px] overflow-y-auto space-y-1 pr-1 font-mono text-xs">
              {/* Master Transcript option */}
              {currentFolderObj?.has_master && (
                <button
                  onClick={() => setSelectedFileRel('MASTER_TRANSCRIPT.txt')}
                  className={`w-full text-right p-2 rounded-lg text-xs transition-all flex items-center justify-between border ${
                    selectedFileRel === 'MASTER_TRANSCRIPT.txt'
                      ? 'bg-blue-600/15 border-blue-500/40 text-blue-300 font-semibold'
                      : 'bg-transparent border-transparent text-slate-400 hover:bg-slate-800/30'
                  }`}
                >
                  <span className="truncate">⭐ MASTER_TRANSCRIPT.txt</span>
                  <span className="text-[10px] uppercase text-emerald-400">Master</span>
                </button>
              )}

              {/* JSON/Video List */}
              {currentFolderObj?.files?.filter(f => f.format === 'json').map((file, idx) => {
                const isSelected = selectedFileRel === file.rel_path || (!selectedFileRel && idx === 0 && !currentFolderObj?.has_master);
                return (
                  <button
                    key={idx}
                    onClick={() => setSelectedFileRel(file.rel_path)}
                    className={`w-full text-right p-2 rounded-lg text-xs transition-all flex items-center justify-between border ${
                      isSelected
                        ? 'bg-blue-600/15 border-blue-500/40 text-blue-300 font-semibold'
                        : 'bg-transparent border-transparent text-slate-400 hover:bg-slate-800/30'
                    }`}
                  >
                    <span className="truncate max-w-[80%]">{file.name.replace('.json', '')}</span>
                    <span className="text-[10px] text-slate-500">{file.size_kb}k</span>
                  </button>
                );
              })}
            </div>
          </div>

        </div>

        {/* Right Pane: Transcript Workbench (8 cols) */}
        <div className="lg:col-span-8 space-y-3">
          
          {/* Workbench Action Toolbar */}
          <div className="workbench-panel p-2.5 rounded-xl flex flex-col sm:flex-row items-center justify-between gap-2.5">
            
            {/* Search Input */}
            <div className="relative flex-1 w-full">
              <Search className="absolute start-2.5 top-2 w-3.5 h-3.5 text-slate-400 pointer-events-none" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder={isAr ? 'بحث سريع في النص... (Ctrl+F)' : 'Search in transcript...'}
                aria-label={isAr ? 'بحث سريع في النص' : 'Search in transcript'}
                className={`w-full ps-8 ${searchQuery ? 'pe-24' : 'pe-3'} py-1.5 rounded-lg bg-dark-950 border border-slate-800 text-white placeholder-slate-500 text-xs focus:outline-none focus:border-cyan-500 transition-colors ${isAr ? 'font-sans' : 'font-mono'}`}
              />
              {searchQuery && (
                <div className="absolute end-2 top-1.5 flex items-center gap-1.5">
                  <span className="text-[10px] text-amber-300 bg-amber-500/10 border border-amber-500/25 px-1.5 py-0.2 rounded font-mono">
                    {filteredSegments.length} {isAr ? 'نتيجة' : 'hits'}
                  </span>
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    aria-label={isAr ? 'مسح البحث' : 'Clear search'}
                    className="p-0.5 text-slate-400 hover:text-white rounded hover:bg-slate-800"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </div>
              )}
            </div>

            {/* Editing and Export Actions */}
            <div className="flex items-center gap-1.5 flex-shrink-0">
              
              {/* Find & Replace Toggle */}
              <button
                onClick={() => setShowReplace(v => !v)}
                className={`flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition-all ${
                  showReplace
                    ? 'bg-purple-600/20 text-purple-300 border-purple-500/40'
                    : 'bg-dark-950 hover:bg-slate-800 text-slate-300 border-slate-800'
                }`}
                title={isAr ? 'بحث واستبدال الأخطاء' : 'Find & Replace'}
              >
                <Replace className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">{isAr ? 'استبدال' : 'Replace'}</span>
              </button>

              {/* Cancel Edit Mode */}
              {isEditing && (
                <button
                  onClick={() => {
                    setEditedSegments(transcriptData?.segments || []);
                    setIsEditing(false);
                    setReplaceCount(null);
                  }}
                  className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-dark-950 hover:bg-slate-800 text-slate-300 border border-slate-800 text-xs transition-colors"
                  title={isAr ? 'إلغاء التعديلات' : 'Discard Edits'}
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">{isAr ? 'إلغاء' : 'Cancel'}</span>
                </button>
              )}

              {/* Toggle Inline Edit Mode */}
              <button
                onClick={() => {
                  if (isEditing) {
                    handleSaveEdits();
                  } else {
                    setIsEditing(true);
                  }
                }}
                disabled={!transcriptData?.segments?.length}
                className={`flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all ${
                  isEditing
                    ? 'bg-emerald-600 text-white border-emerald-500 shadow-sm'
                    : 'bg-dark-950 hover:bg-slate-800 text-slate-300 border-slate-800'
                }`}
              >
                {isEditing ? (
                  <>
                    <Save className="w-3.5 h-3.5" />
                    <span>{isSaving ? (isAr ? 'جاري الحفظ...' : 'Saving...') : (isAr ? 'حفظ التعديلات' : 'Save Edits')}</span>
                  </>
                ) : (
                  <>
                    <Edit3 className="w-3.5 h-3.5 text-blue-400" />
                    <span>{isAr ? 'تعديل النص' : 'Edit Mode'}</span>
                  </>
                )}
              </button>

              {/* Copy Full Text */}
              <button
                onClick={handleCopyText}
                className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-dark-950 hover:bg-slate-800 text-slate-300 border border-slate-800 text-xs transition-colors"
                title={isAr ? 'نسخ النص بالكامل' : 'Copy All Text'}
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                <span className="hidden sm:inline">{copied ? (isAr ? 'تم!' : 'Copied') : (isAr ? 'نسخ' : 'Copy')}</span>
              </button>

              {/* Export Dropdown (Click-based with outside dismiss) */}
              <div className="relative" ref={exportRef}>
                <button 
                  onClick={() => setIsExportOpen(v => !v)}
                  className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-sm transition-all"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>{isAr ? 'تصدير' : 'Export'}</span>
                  <ChevronDown className="w-3 h-3 ml-0.5 opacity-70" />
                </button>
                {isExportOpen && (
                  <div className="absolute ltr:right-0 rtl:left-0 top-full mt-1 w-52 workbench-panel rounded-xl border border-slate-700 py-1.5 shadow-2xl z-50 animate-fadeIn">
                    <button onClick={() => handleDownload('srt')} className="w-full text-right px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 flex items-center justify-between">
                      <span>{isAr ? 'ترجمة قياسية (SRT)' : 'Subtitles (SRT)'}</span>
                      <span className="font-mono text-cyan-400 text-[10px]">SRT</span>
                    </button>
                    <button onClick={() => handleDownload('txt')} className="w-full text-right px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 flex items-center justify-between">
                      <span>{isAr ? 'نص عادي (TXT)' : 'Plain Text (TXT)'}</span>
                      <span className="font-mono text-slate-400 text-[10px]">TXT</span>
                    </button>
                    <button onClick={() => handleDownload('vtt')} className="w-full text-right px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 flex items-center justify-between">
                      <span>{isAr ? 'تسميات الويب (VTT)' : 'WebVTT (VTT)'}</span>
                      <span className="font-mono text-indigo-400 text-[10px]">VTT</span>
                    </button>
                    <button onClick={() => handleDownload('json')} className="w-full text-right px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 flex items-center justify-between">
                      <span>{isAr ? 'بيانات دقيقة (JSON)' : 'Full Data (JSON)'}</span>
                      <span className="font-mono text-purple-400 text-[10px]">JSON</span>
                    </button>
                    <div className="border-t border-slate-800 my-1"></div>
                    <button onClick={() => handleDownload('master')} className="w-full text-right px-3 py-2 text-xs text-emerald-300 hover:bg-slate-800 font-semibold flex items-center justify-between">
                      <span>{isAr ? 'النص المجمع (Master)' : 'Master File'}</span>
                      <span className="font-mono text-emerald-400 text-[10px]">ALL</span>
                    </button>
                  </div>
                )}
              </div>
            </div>

          </div>

          {/* Find & Replace Bar */}
          {showReplace && (
            <div className="workbench-panel p-3 rounded-xl border border-purple-500/30 space-y-2 animate-fadeIn bg-purple-950/10">
              <div className="flex items-center justify-between text-xs text-purple-300 font-semibold">
                <div className="flex items-center gap-1.5">
                  <Replace className="w-3.5 h-3.5" />
                  <span>{isAr ? 'تصحيح الأخطاء السريع (بحث واستبدال في كامل النص)' : 'Find & Replace All'}</span>
                </div>
                <button onClick={() => setShowReplace(false)} className="text-slate-400 hover:text-white">
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 text-xs">
                <input
                  type="text"
                  value={findText}
                  onChange={(e) => setFindText(e.target.value)}
                  placeholder={isAr ? 'الكلمة المراد تصحيحها (مثال: الطبيب)' : 'Find text...'}
                  aria-label={isAr ? 'الكلمة المراد تصحيحها' : 'Find text'}
                  className={`sm:col-span-5 px-3 py-1.5 rounded-lg bg-dark-950 border border-slate-800 text-white placeholder-slate-500 text-xs focus:outline-none focus:border-purple-500 ${isAr ? 'font-sans' : 'font-mono'}`}
                />
                <input
                  type="text"
                  value={replaceText}
                  onChange={(e) => setReplaceText(e.target.value)}
                  placeholder={isAr ? 'الكلمة البديلة الصحيحة (مثال: Topic)' : 'Replace with...'}
                  aria-label={isAr ? 'الكلمة البديلة الصحيحة' : 'Replace with'}
                  className={`sm:col-span-5 px-3 py-1.5 rounded-lg bg-dark-950 border border-slate-800 text-white placeholder-slate-500 text-xs focus:outline-none focus:border-purple-500 ${isAr ? 'font-sans' : 'font-mono'}`}
                />
                <button
                  onClick={handleReplaceAll}
                  disabled={!findText.trim()}
                  className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-500 disabled:opacity-40 text-white font-semibold text-xs transition-colors"
                >
                  {isAr ? 'استبدال الكل' : 'Replace All'}
                </button>
              </div>

              {replaceCount !== null && (
                <div className="text-[11px] text-purple-300 font-mono">
                  {replaceCount > 0
                    ? (isAr ? `✓ تم استبدال ${replaceCount} تطابق بنجاح. لا تنس الضغط على "حفظ التعديلات".` : `✓ Replaced ${replaceCount} occurrences. Remember to click "Save Edits".`)
                    : (isAr ? 'لم يتم العثور على أي تطابقات.' : 'No matches found.')}
                </div>
              )}
            </div>
          )}

          {/* Toast Notification on Save */}
          {saveToast && (
            <div className="p-2.5 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs flex items-center gap-2 animate-fadeIn">
              <CheckCircle2 className="w-4 h-4" />
              <span>{isAr ? 'تم حفظ التعديلات بنجاح في ملفات JSON و TXT و SRT و VTT!' : 'Edits successfully saved to JSON, TXT, SRT, and VTT!'}</span>
            </div>
          )}

          {/* Transcript Document View */}
          <div className="workbench-panel rounded-xl p-4 min-h-[520px] max-h-[640px] overflow-y-auto space-y-2">
            
            {loading ? (
              <div className="flex flex-col items-center justify-center pt-32 text-slate-400 space-y-2">
                <div className="w-6 h-6 border-2 border-blue-500 border-t-transparent rounded-full animate-spin"></div>
                <span className="text-xs font-mono">{isAr ? 'جاري قراءة النص...' : 'Loading transcript data...'}</span>
              </div>
            ) : !transcriptData ? (
              <div className="text-center pt-32 text-slate-500 text-xs font-mono">
                {isAr ? 'اختر ملفاً من القائمة الجانبية لمعاينته والعمل عليه.' : 'Select a media file from playlist to begin.'}
              </div>
            ) : (
              <div>
                
                {/* File Metadata Bar */}
                <div className="flex items-center justify-between pb-3 mb-3 border-b border-slate-800/80 text-[11px] text-slate-400 font-mono">
                  <div className="flex items-center gap-3">
                    <span className="font-semibold text-slate-200">{transcriptData.title}</span>
                    {transcriptData.language && (
                      <span className="px-1.5 py-0.5 rounded bg-dark-950 border border-slate-800 text-blue-400 uppercase text-[10px]">
                        {transcriptData.language}
                      </span>
                    )}
                    {transcriptData.duration > 0 && (
                      <span>{formatSec(transcriptData.duration)}</span>
                    )}
                  </div>
                  <span className="text-slate-500">
                    {filteredSegments.length} {isAr ? 'مقطع' : 'segments'}
                  </span>
                </div>

                {/* Segments Stream */}
                {filteredSegments.length > 0 ? (
                  <div className="space-y-1.5">
                    {filteredSegments.map(({ seg, origIdx }) => {
                      const isActive = currentTime >= seg.start && currentTime <= seg.end;
                      return (
                        <div
                          key={origIdx}
                          ref={isActive ? activeSegmentRef : null}
                          className={`p-2.5 rounded-lg border transition-all flex flex-col sm:flex-row sm:items-start gap-2.5 group ${
                            isActive
                              ? 'segment-active border-blue-500/50 bg-blue-500/10'
                              : 'border-transparent hover:border-slate-800 hover:bg-slate-800/20'
                          }`}
                        >
                          {/* Jump to Time Button */}
                          <button
                            onClick={() => setCurrentTime(seg.start)}
                            title={isAr ? 'الانتقال لهذا التوقيت في المشغل' : 'Jump audio to this timestamp'}
                            className="flex-shrink-0 flex items-center gap-1 px-2 py-1 rounded bg-dark-950 hover:bg-blue-600 hover:text-white text-slate-400 font-mono text-[11px] border border-slate-800 transition-colors"
                          >
                            <Play className="w-2.5 h-2.5 fill-current" />
                            <span>{formatSec(seg.start)}</span>
                          </button>

                          {/* Text Body: Either editable input or readable text */}
                          {isEditing ? (
                            <textarea
                              rows={2}
                              value={seg.text}
                              onChange={(e) => handleSegmentTextChange(origIdx, e.target.value)}
                              className="flex-1 w-full bg-dark-950 border border-slate-700 rounded-lg p-2 text-xs text-white focus:outline-none focus:border-blue-500 font-sans"
                            />
                          ) : (
                            <p className="text-slate-200 text-xs sm:text-sm leading-relaxed flex-1 selection:bg-blue-500/30">
                              {renderHighlightedText(seg.text)}
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div className="p-4 bg-dark-950 rounded-lg font-mono text-xs text-slate-300 whitespace-pre-wrap leading-relaxed">
                    {transcriptData.raw_text || transcriptData.text}
                  </div>
                )}

              </div>
            )}

          </div>

        </div>

      </div>
    </div>
  );
}
