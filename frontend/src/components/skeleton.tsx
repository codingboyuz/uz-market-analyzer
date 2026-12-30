export function PageSkeleton() {
  return (
    <div className="animate-pulse" aria-label="Yuklanmoqda">
      <div className="h-7 w-56 rounded bg-border mb-3" />
      <div className="h-4 w-96 max-w-full rounded bg-border mb-6" />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-5">
        {[0, 1, 2, 3].map((i) => <div key={i} className="card h-24" />)}
      </div>
      <div className="card h-72" />
    </div>
  );
}
