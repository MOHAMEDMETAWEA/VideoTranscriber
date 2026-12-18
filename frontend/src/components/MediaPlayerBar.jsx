import React, { useRef, useState, useEffect } from 'react';
import { 
  Play, Pause, RotateCcw, RotateCw, Volume2, VolumeX, 
  FastForward, Music, Film, Check 
} from 'lucide-react';

export default function MediaPlayerBar({ 
  mediaPath, 
  title, 
  currentTime, 
  setCurrentTime, 
  duration, 
  setDuration,
  lang 
}) {
  const isAr = lang === 'ar';
  const audioRef = useRef(null);

  const [isPlaying, setIsPlaying] = useState(false);
  const [playbackRate, setPlaybackRate] = useState(1.0);
  const [volume, setVolume] = useState(1.0);
  const [isMuted, setIsMuted] = useState(false);

  // Sync playback rate
  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRate;
    }
  }, [playbackRate]);

  // Sync media source when mediaPath changes
  useEffect(() => {
    if (audioRef.current && mediaPath) {
      audioRef.current.src = `/api/media/stream?path=${encodeURIComponent(mediaPath)}`;
      audioRef.current.load();
      setIsPlaying(false);
    }
  }, [mediaPath]);

  const togglePlay = () => {
    if (!audioRef.current) return;
    if (isPlaying) {
      audioRef.current.pause();
      setIsPlaying(false);
    } else {
      audioRef.current.play().then(() => setIsPlaying(true)).catch(err => {
        console.warn('Playback error (possibly file format or local path issue):', err);
      });
    }
  };

  const jumpSeconds = (seconds) => {
    if (!audioRef.current) return;
    const newTime = Math.max(0, Math.min(duration || audioRef.current.duration || 0, audioRef.current.currentTime + seconds));
    audioRef.current.currentTime = newTime;
    setCurrentTime(newTime);
  };

  const handleSeek = (e) => {
    const newTime = parseFloat(e.target.value);
    if (audioRef.current) {
      audioRef.current.currentTime = newTime;
    }
    setCurrentTime(newTime);
  };

  const handleTimeUpdate = () => {
    if (audioRef.current) {
      setCurrentTime(audioRef.current.currentTime);
      if (!duration && audioRef.current.duration) {
        setDuration(audioRef.current.duration);
      }
    }
  };

  const formatTime = (secs) => {
    if (!secs || isNaN(secs)) return '00:00';
    const m = Math.floor(secs / 60);
    const s = Math.floor(secs % 60);
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  if (!mediaPath) {
    return null;
  }

  return (
    <div className="w-full bg-dark-900 border border-slate-800 rounded-xl p-3 flex flex-col sm:flex-row items-center justify-between gap-3 shadow-lg select-none">
      
      {/* Hidden Native Audio Element */}
      <audio
        ref={audioRef}
        onTimeUpdate={handleTimeUpdate}
        onEnded={() => setIsPlaying(false)}
        onLoadedMetadata={() => {
          if (audioRef.current && audioRef.current.duration) {
            setDuration(audioRef.current.duration);
          }
        }}
      />

      {/* Left: Media Title & Status */}
      <div className="flex items-center gap-2.5 truncate max-w-xs">
        <div className="w-8 h-8 rounded-lg bg-blue-600/20 text-blue-400 flex items-center justify-center flex-shrink-0">
          <Film className="w-4 h-4" />
        </div>
        <div className="truncate">
          <div className="text-xs font-semibold text-white truncate font-mono">{title}</div>
          <div className="text-[10px] text-slate-400 flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
            <span>{isAr ? 'مشغل الوسائط المباشر' : 'Live Synchronized Audio'}</span>
          </div>
        </div>
      </div>

      {/* Center: Playback Controls & Scrubber */}
      <div className="flex-1 flex flex-col items-center gap-1.5 max-w-xl w-full">
        
        {/* Button Controls */}
        <div className="flex items-center gap-3">
          <button
            onClick={() => jumpSeconds(-5)}
            title={isAr ? 'تراجع 5 ثوانٍ' : 'Rewind 5s'}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
          >
            <RotateCcw className="w-4 h-4" />
          </button>

          <button
            onClick={togglePlay}
            className="w-9 h-9 rounded-xl bg-blue-600 hover:bg-blue-500 text-white flex items-center justify-center shadow-md shadow-blue-600/30 transition-all active:scale-95"
          >
            {isPlaying ? <Pause className="w-4 h-4 fill-current" /> : <Play className="w-4 h-4 fill-current ml-0.5" />}
          </button>

          <button
            onClick={() => jumpSeconds(5)}
            title={isAr ? 'تقدم 5 ثوانٍ' : 'Forward 5s'}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
          >
            <RotateCw className="w-4 h-4" />
          </button>
        </div>

        {/* Timeline Slider with Counters */}
        <div className="w-full flex items-center gap-2.5 text-[11px] font-mono text-slate-400">
          <span className="w-10 text-right">{formatTime(currentTime)}</span>
          <input
            type="range"
            min={0}
            max={duration || 100}
            step={0.1}
            value={currentTime || 0}
            onChange={handleSeek}
            className="flex-1 h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-blue-500"
          />
          <span className="w-10 text-left">{formatTime(duration)}</span>
        </div>

      </div>

      {/* Right: Speed Multiplier & Volume */}
      <div className="flex items-center gap-2">
        {/* Speed Selector */}
        <div className="flex items-center bg-dark-950 rounded-lg border border-slate-800 p-0.5 text-[11px] font-mono">
          {[1.0, 1.25, 1.5, 2.0].map((rate) => (
            <button
              key={rate}
              onClick={() => setPlaybackRate(rate)}
              className={`px-1.5 py-0.5 rounded transition-colors ${
                playbackRate === rate ? 'bg-blue-600 text-white font-bold' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {rate}x
            </button>
          ))}
        </div>

        {/* Volume Mute Toggle */}
        <button
          onClick={() => {
            if (audioRef.current) {
              audioRef.current.muted = !isMuted;
              setIsMuted(!isMuted);
            }
          }}
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800"
        >
          {isMuted ? <VolumeX className="w-4 h-4 text-rose-400" /> : <Volume2 className="w-4 h-4" />}
        </button>
      </div>

    </div>
  );
}
