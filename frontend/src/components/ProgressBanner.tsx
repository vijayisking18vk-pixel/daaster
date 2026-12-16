"use client";

import { useEffect, useState } from "react";
import { getTaskProgress } from "@/lib/api";

export function ProgressBanner({
  taskId,
  active,
}: {
  taskId: string | null;
  active: boolean;
}) {
  const [step, setStep] = useState("Starting...");
  const [percent, setPercent] = useState(5);
  const [detail, setDetail] = useState("");
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (!active || !taskId) {
      setElapsed(0);
      return;
    }
    setStep("Initializing...");
    setPercent(5);
    setDetail("");

    const startedAt = Date.now();
    const timer = setInterval(async () => {
      setElapsed(Math.round((Date.now() - startedAt) / 1000));
      try {
        const res = await getTaskProgress(taskId);
        setStep(res.step);
        setPercent(res.percent);
        setDetail(res.detail);
      } catch {
        // ignore transient poll errors
      }
    }, 650);

    return () => clearInterval(timer);
  }, [active, taskId]);

  if (!active || !taskId) return null;

  return (
    <div className="p-4 bg-[#161616] border border-[#FF86BE]/60 space-y-2">
      <div className="flex items-center justify-between text-xs font-mono">
        <span className="text-white font-medium">{step}</span>
        <span className="text-[#FF86BE]">
          {percent}% · {elapsed}s
        </span>
      </div>
      <div className="h-2 w-full bg-[#111111] border border-[#262626] overflow-hidden">
        <div
          className="h-full bg-[#FF86BE] transition-all duration-300"
          style={{ width: `${Math.max(5, Math.min(100, percent))}%` }}
        />
      </div>
      {detail && <div className="text-[11px] font-mono text-[#A1A1AA]">{detail}</div>}
    </div>
  );
}
