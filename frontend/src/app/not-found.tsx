import Link from "next/link";

export default function NotFound() {
  return (
    <div className="card p-8 text-center">
      <h1 className="text-2xl font-semibold">Sahifa topilmadi</h1>
      <p className="mt-2 text-sm text-muted">Havola eskirgan yoki manzil noto&apos;g&apos;ri yozilgan bo&apos;lishi mumkin.</p>
      <div className="mt-5 flex justify-center gap-4 text-sm">
        <Link href="/" className="text-accent hover:underline">Bosh sahifa</Link>
        <Link href="/stocks" className="text-accent hover:underline">Aksiyalar ro&apos;yxati</Link>
      </div>
    </div>
  );
}
