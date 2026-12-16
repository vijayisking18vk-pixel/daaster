export function PhasePlaceholder({
  title,
  phase,
  description,
}: {
  title: string;
  phase: string;
  description: string;
}) {
  return (
    <div className="max-w-4xl space-y-4">
      <div className="border-b border-[#262626] pb-4 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-medium tracking-tight text-white">
            {title}
          </h1>
          <p className="text-sm text-[#A1A1AA] mt-1">{description}</p>
        </div>
        <span className="px-2.5 py-1 text-xs font-mono border border-[#262626] bg-[#161616] text-[#A1A1AA]">
          {phase}
        </span>
      </div>

      <div className="p-6 bg-[#161616] border border-[#262626] text-sm text-[#A1A1AA]">
        This module is scheduled for{" "}
        <span className="text-white font-mono">{phase}</span>. Phase 1
        establishes the application shell, local database, and verified
        frontend-to-backend connectivity.
      </div>
    </div>
  );
}
