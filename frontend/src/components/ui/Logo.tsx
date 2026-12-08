import React from 'react';

interface LogoProps {
  size?: 'sm' | 'md' | 'lg';
  showSubtitle?: boolean;
  showWordmark?: boolean;
  variant?: 'default' | 'light';
  className?: string;
}

export function Logo({
  size = 'md',
  showSubtitle = true,
  showWordmark = true,
  variant = 'default',
  className = '',
}: LogoProps) {
  const pixelSize = {
    sm: 30,
    md: 38,
    lg: 46,
  }[size];

  const iconDimensions = {
    sm: 'w-[30px] h-[30px]',
    md: 'w-[38px] h-[38px]',
    lg: 'w-[46px] h-[46px]',
  }[size];

  const titleSize = {
    sm: 'text-base',
    md: 'text-xl',
    lg: 'text-2xl',
  }[size];

  const isLight = variant === 'light';

  return (
    <div className={`inline-flex items-center gap-3 select-none ${className}`}>
      {/* Netrasaathi Geometric Vector Mark: Vision Contour + Voice Waveform */}
      <div
        className={`relative ${iconDimensions} shrink-0`}
        style={{
          width: `${pixelSize}px`,
          height: `${pixelSize}px`,
          minWidth: `${pixelSize}px`,
          minHeight: `${pixelSize}px`,
        }}
      >
        <svg
          viewBox="0 0 48 48"
          width={pixelSize}
          height={pixelSize}
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          className="w-full h-full drop-shadow-xs"
          style={{
            width: `${pixelSize}px`,
            height: `${pixelSize}px`,
            maxWidth: `${pixelSize}px`,
            maxHeight: `${pixelSize}px`,
          }}
          aria-hidden="true"
        >
          <defs>
            <linearGradient id="nsLogoBg" x1="4" y1="4" x2="44" y2="44" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#1E3A8A" />
              <stop offset="55%" stopColor="#1D4ED8" />
              <stop offset="100%" stopColor="#0284C7" />
            </linearGradient>
            <linearGradient id="nsWaveAccent" x1="18" y1="16" x2="30" y2="32" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#7DD3FC" />
              <stop offset="100%" stopColor="#38BDF8" />
            </linearGradient>
          </defs>

          {/* Architectural Rounded Mark Surface */}
          <rect
            x="2"
            y="2"
            width="44"
            height="44"
            rx="12"
            fill="url(#nsLogoBg)"
          />
          <rect
            x="2.75"
            y="2.75"
            width="42.5"
            height="42.5"
            rx="11.25"
            stroke="#FFFFFF"
            strokeOpacity="0.16"
            strokeWidth="1.5"
          />

          {/* Clean Vision Contour (Book & Eye Synthesis) */}
          <path
            d="M8.5 24C12.8 16.8 18.1 13.5 24 13.5C29.9 13.5 35.2 16.8 39.5 24C35.2 31.2 29.9 34.5 24 34.5C18.1 34.5 12.8 31.2 8.5 24Z"
            stroke="#FFFFFF"
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          />

          {/* Balanced Center Voice Equalizer Bars (Acoustic Companion) */}
          <rect x="19" y="19.5" width="2.5" height="9" rx="1.25" fill="url(#nsWaveAccent)" />
          <rect x="22.75" y="16.5" width="2.5" height="15" rx="1.25" fill="#FFFFFF" />
          <rect x="26.5" y="19.5" width="2.5" height="9" rx="1.25" fill="url(#nsWaveAccent)" />
        </svg>
      </div>

      {/* Brand Wordmark */}
      {showWordmark && (
        <div className="leading-tight text-left">
          <span
            className={`${titleSize} font-extrabold tracking-tight block ${
              isLight ? 'text-white' : 'text-slate-900'
            }`}
          >
            Netrasaathi
          </span>
          {showSubtitle && (
            <span
              className={`text-[10px] font-bold tracking-wider uppercase block ${
                isLight ? 'text-sky-300' : 'text-blue-700'
              }`}
            >
              Accessible AI Study Assistant
            </span>
          )}
        </div>
      )}
    </div>
  );
}
