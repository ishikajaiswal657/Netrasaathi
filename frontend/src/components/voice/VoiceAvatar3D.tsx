'use client';

import React from 'react';
import { Mic, Volume2, Sparkles, BookOpen } from 'lucide-react';

export type AvatarState = 'idle' | 'listening' | 'speaking' | 'thinking';

interface VoiceAvatar3DProps {
  state?: AvatarState;
  size?: 'sm' | 'md' | 'lg' | 'xl';
  speechBubbleText?: string | null;
  onClick?: () => void;
  className?: string;
  showBadges?: boolean;
}

const WAVE_BAR_SPECS = [
  { base: 24, active: 44, delay: '0ms' },
  { base: 36, active: 68, delay: '120ms' },
  { base: 52, active: 88, delay: '220ms' },
  { base: 68, active: 100, delay: '80ms' },
  { base: 52, active: 84, delay: '260ms' },
  { base: 36, active: 64, delay: '160ms' },
  { base: 24, active: 42, delay: '40ms' },
];

export function VoiceAvatar3D({
  state = 'idle',
  size = 'md',
  speechBubbleText,
  onClick,
  className = '',
  showBadges = true,
}: VoiceAvatar3DProps) {
  const config = {
    sm: { box: 68, orb: 54, barWidth: 3, gap: 3, badgeSize: 'w-6 h-6', iconSize: 12 },
    md: { box: 112, orb: 90, barWidth: 4, gap: 4, badgeSize: 'w-7 h-7', iconSize: 13 },
    lg: { box: 152, orb: 124, barWidth: 5, gap: 5, badgeSize: 'w-8 h-8', iconSize: 15 },
    xl: { box: 204, orb: 168, barWidth: 6, gap: 6, badgeSize: 'w-10 h-10', iconSize: 18 },
  }[size];

  const isSpeaking = state === 'speaking';
  const isListening = state === 'listening';
  const isThinking = state === 'thinking';

  const orbSurfaceClass = isListening
    ? 'from-rose-50 via-white to-amber-50 border-rose-200/80 shadow-[0_10px_28px_rgba(225,29,72,0.12)]'
    : isSpeaking
    ? 'from-sky-50 via-white to-teal-50 border-sky-200/90 shadow-[0_12px_32px_rgba(2,132,199,0.16)]'
    : isThinking
    ? 'from-indigo-50 via-white to-sky-50 border-indigo-200/80 shadow-[0_10px_28px_rgba(79,70,229,0.13)]'
    : 'from-slate-50 via-white to-sky-50/90 border-blue-200/75 shadow-[0_8px_24px_rgba(37,99,235,0.10)]';

  const barGradientClass = isListening
    ? 'from-rose-500 to-amber-400'
    : isSpeaking
    ? 'from-blue-600 via-sky-500 to-teal-400'
    : isThinking
    ? 'from-indigo-600 to-sky-400'
    : 'from-blue-500/85 to-sky-400/85';

  const auraClass = isListening
    ? 'bg-rose-200/45 scale-110'
    : isSpeaking
    ? 'bg-sky-200/50 scale-115 animate-glow-pulse motion-reduce:animate-none'
    : isThinking
    ? 'bg-indigo-200/45 scale-105 animate-glow-pulse motion-reduce:animate-none'
    : 'bg-blue-100/45 scale-100';

  const maxWaveHeightPx = Math.round(config.orb * 0.48);

  return (
    <div
      className={`relative inline-flex flex-col items-center justify-center select-none ${className}`}
      onClick={onClick}
      role={onClick ? 'button' : 'img'}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={(e) => {
        if (onClick && (e.key === 'Enter' || e.key === ' ')) {
          e.preventDefault();
          onClick();
        }
      }}
      aria-label={`Netrasaathi calm voice companion (${state})`}
    >
      {/* Clean Calm Status Pill */}
      {speechBubbleText && (
        <div className="mb-2.5 z-20 max-w-xs pointer-events-none">
          <div className="bg-white/95 backdrop-blur-md text-slate-700 text-xs font-semibold px-3.5 py-1 rounded-full shadow-xs border border-slate-200/90 flex items-center gap-2">
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${
                isSpeaking
                  ? 'bg-emerald-500 animate-pulse motion-reduce:animate-none'
                  : isListening
                  ? 'bg-rose-500 animate-pulse motion-reduce:animate-none'
                  : isThinking
                  ? 'bg-indigo-500 animate-pulse motion-reduce:animate-none'
                  : 'bg-blue-500'
              }`}
              aria-hidden="true"
            />
            <span className="truncate">{speechBubbleText}</span>
          </div>
        </div>
      )}

      {/* Calming Acoustic Wave Stage */}
      <div
        className="relative flex items-center justify-center"
        style={{ width: `${config.box}px`, height: `${config.box}px` }}
      >
        {/* Soft Ambient Halo */}
        <div
          className={`absolute inset-2 rounded-full blur-xl transition-all duration-700 pointer-events-none ${auraClass}`}
          aria-hidden="true"
        />

        {/* Gentle Concentric Ripple Rings */}
        <div
          className={`absolute inset-1 rounded-full border transition-all duration-500 pointer-events-none ${
            isListening
              ? 'border-rose-300/75 animate-ping motion-reduce:animate-none'
              : isSpeaking
              ? 'border-sky-300/70 scale-105'
              : isThinking
              ? 'border-indigo-300/65 border-dashed animate-spin-slow motion-reduce:animate-none'
              : 'border-blue-200/60'
          }`}
          aria-hidden="true"
        />

        {/* Core Voice-Wave Orb */}
        <div
          className={`relative z-10 rounded-full bg-gradient-to-br border flex items-center justify-center transition-transform duration-300 ${orbSurfaceClass} ${
            onClick ? 'cursor-pointer hover:scale-[1.03] active:scale-[0.98]' : ''
          }`}
          style={{ width: `${config.orb}px`, height: `${config.orb}px` }}
        >
          {/* Inner Subtle Horizon Ring */}
          <div
            className="absolute inset-2 rounded-full border border-slate-200/50 pointer-events-none"
            aria-hidden="true"
          />

          {/* Balanced Acoustic Wave Bars */}
          <div
            className="relative z-10 flex items-center justify-center"
            style={{ gap: `${config.gap}px`, height: `${maxWaveHeightPx}px` }}
            aria-hidden="true"
          >
            {WAVE_BAR_SPECS.map((bar, idx) => {
              const isAnimated = isSpeaking || isListening || isThinking;
              const heightPct = isAnimated ? bar.active : bar.base;
              const barPx = Math.max(4, Math.round((maxWaveHeightPx * heightPct) / 100));
              return (
                <span
                  key={idx}
                  className={`rounded-full bg-gradient-to-t ${barGradientClass} transition-all duration-300 ${
                    isAnimated ? 'calm-wave-bar motion-reduce:animate-none' : ''
                  }`}
                  style={{
                    width: `${config.barWidth}px`,
                    height: `${barPx}px`,
                    animationDelay: isAnimated ? bar.delay : undefined,
                  }}
                />
              );
            })}
          </div>
        </div>

        {/* Minimal Status Corner Badge */}
        {showBadges && size !== 'sm' && (
          <div
            className={`absolute bottom-1 right-1 z-20 ${config.badgeSize} rounded-full flex items-center justify-center shadow-sm border border-white transition-colors ${
              isListening
                ? 'bg-rose-600 text-white'
                : isSpeaking
                ? 'bg-blue-600 text-white'
                : isThinking
                ? 'bg-indigo-600 text-white'
                : 'bg-white text-blue-600 border-slate-200'
            }`}
            aria-hidden="true"
          >
            {isListening ? (
              <Mic size={config.iconSize} />
            ) : isSpeaking ? (
              <Volume2 size={config.iconSize} />
            ) : isThinking ? (
              <Sparkles size={config.iconSize} />
            ) : (
              <BookOpen size={config.iconSize} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export const VoiceWaveAvatar = VoiceAvatar3D;
