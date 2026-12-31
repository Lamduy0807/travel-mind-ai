// Our own drawings for the destination cards: no photographs, so nothing to license.
import type { ReactNode } from "react";

export type Scene = "dalat" | "hoian" | "danang" | "phuquoc";

function Sky({ id, top, bottom }: { id: string; top: string; bottom: string }) {
  return (
    <>
      <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor={top} />
        <stop offset="1" stopColor={bottom} />
      </linearGradient>
      <rect width="300" height="380" fill={`url(#${id})`} />
    </>
  );
}

const pine = (x: number, y: number, size: number, fill: string) => (
  <path
    key={`${x}-${y}`}
    d={`M${x} ${y}l${size * 0.5} ${size * 1.6}h-${size}z M${x} ${y + size * 0.7}l${size * 0.65} ${size * 1.6}h-${size * 1.3}z`}
    fill={fill}
  />
);

const lantern = (x: number, y: number, r: number, fill: string) => (
  <g key={`${x}-${y}`}>
    <path d={`M${x} 0V${y - r}`} stroke="#f7d9a0" strokeWidth="1.5" />
    <ellipse cx={x} cy={y} rx={r} ry={r * 1.15} fill={fill} />
    <ellipse cx={x} cy={y} rx={r * 0.45} ry={r * 1.15} fill="none" stroke="#fff3" strokeWidth="2" />
    <rect x={x - r * 0.4} y={y - r * 1.35} width={r * 0.8} height={r * 0.3} fill="#f2b134" />
    <rect x={x - r * 0.4} y={y + r * 1.05} width={r * 0.8} height={r * 0.3} fill="#f2b134" />
    <path d={`M${x} ${y + r * 1.35}v${r}`} stroke="#f2b134" strokeWidth="3" />
  </g>
);

const SCENES: Record<Scene, ReactNode> = {
  // Pine hills in the morning mist.
  dalat: (
    <>
      <Sky id="sky-dalat" top="#6d4bb3" bottom="#f6c6a8" />
      <circle cx="215" cy="95" r="34" fill="#ffe3a8" />
      <path d="M0 230Q80 160 170 220T300 200V380H0z" fill="#8a6cc0" />
      <path d="M0 275Q100 215 190 270T300 255V380H0z" fill="#4d7a6b" />
      <rect y="262" width="300" height="14" fill="#fff" opacity="0.25" />
      <path d="M0 320Q90 285 180 318T300 305V380H0z" fill="#25473f" />
      {[pine(40, 235, 34, "#1d3a33"), pine(85, 262, 26, "#1d3a33"), pine(250, 228, 38, "#1d3a33")]}
      {[pine(210, 270, 24, "#2f574c"), pine(140, 290, 20, "#2f574c")]}
    </>
  ),
  // Lanterns over the old town at night.
  hoian: (
    <>
      <Sky id="sky-hoian" top="#1d1446" bottom="#8a3b72" />
      <path d="M0 300l40-42 40 42v-26l48-40 48 40v20l38-36 38 36 48-30v116H0z" fill="#241234" />
      {[60, 118, 190, 246].map((x) => (
        <rect key={x} x={x} y="316" width="16" height="22" rx="3" fill="#f7b64a" />
      ))}
      {[lantern(52, 78, 26, "#e0473e"), lantern(128, 142, 34, "#f08a2c")]}
      {[lantern(216, 88, 30, "#d8356f"), lantern(268, 176, 20, "#e9b02f"), lantern(30, 190, 16, "#f08a2c")]}
    </>
  ),
  // A long bridge over the river, under an evening sky.
  danang: (
    <>
      <Sky id="sky-danang" top="#2b4a8f" bottom="#f59e8b" />
      <circle cx="80" cy="120" r="28" fill="#ffd9a0" />
      <path d="M0 255h55v-70h30v70h25v-105h34v105h156v125H0z" fill="#352a66" />
      <rect y="262" width="300" height="118" fill="#2f5c9a" />
      <path d="M-10 262q55-95 110 0q55-95 110 0q55-95 110 0" fill="none" stroke="#f2b134" strokeWidth="9" />
      <rect y="258" width="300" height="9" fill="#1f1747" />
      {[30, 95, 150, 215, 270].map((x, i) => (
        <path key={x} d={`M${x} ${290 + (i % 2) * 24}h26`} stroke="#ffd9a0" strokeWidth="4" opacity="0.7" />
      ))}
    </>
  ),
  // Palms on a sandy beach.
  phuquoc: (
    <>
      <Sky id="sky-phuquoc" top="#3aa6c9" bottom="#e6f6f2" />
      <circle cx="232" cy="78" r="30" fill="#fff2b8" />
      <rect y="210" width="300" height="80" fill="#1f93ad" />
      <path d="M20 232h60M160 250h80M100 272h40" stroke="#fff" strokeWidth="4" opacity="0.6" />
      <path d="M0 285Q150 255 300 300v80H0z" fill="#f4d9a6" />
      <path d="M70 330Q60 220 105 135" fill="none" stroke="#6b4a2b" strokeWidth="11" strokeLinecap="round" />
      <path
        d="M105 135q-60-30-95 18q48-22 95-14q-25-55-72-50q48 10 72 46q18-58 75-48q-45 6-72 52q52-30 88 12q-45-22-90-10q30 14 36 52q-18-34-41-48z"
        fill="#1f6b4a"
      />
    </>
  ),
};

export function Art({ scene }: { scene: Scene }) {
  return (
    <svg viewBox="0 0 300 380" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      {SCENES[scene]}
    </svg>
  );
}
