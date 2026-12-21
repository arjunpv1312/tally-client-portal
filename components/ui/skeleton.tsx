import type { CSSProperties } from "react";

type SkeletonProps = {
  className?: string;
  style?: CSSProperties;
};

export function Skeleton({ className = "", style }: SkeletonProps) {
  return (
    <div
      aria-hidden="true"
      className={`tally-sync-shimmer rounded-md bg-slate-200/70 dark:bg-white/5 ${className}`}
      style={style}
    />
  );
}
