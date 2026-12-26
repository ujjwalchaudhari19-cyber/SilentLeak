import React from 'react';

export default function SilentLeakLogo({ size = 24, light = false }) {
  const strokeMain = light ? '#FFFFFF' : '#0D1526';
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 36 36"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      {/* Top half of geometric S */}
      <path
        d="M27 7H14.5C11.4624 7 9 9.46243 9 12.5C9 15.5376 11.4624 18 14.5 18H21.5"
        stroke={strokeMain}
        strokeWidth="4.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Bottom half of geometric S */}
      <path
        d="M9 29H21.5C24.5376 29 27 26.5376 27 23.5C27 20.4624 24.5376 18 21.5 18H14.5"
        stroke={strokeMain}
        strokeWidth="4.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Emerald diagonal leak slash */}
      <path
        d="M15.5 21.5L20.5 14.5"
        stroke="#10B981"
        strokeWidth="3.6"
        strokeLinecap="round"
      />
    </svg>
  );
}
