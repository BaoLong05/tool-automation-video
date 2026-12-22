export default function ComingSoon({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">{title}</h1>
      <div className="rounded-lg border border-dashed border-zinc-300 bg-white p-6">
        <p className="text-sm font-medium text-zinc-700">Màn hình này sẽ có ở giai đoạn tiếp theo:</p>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-zinc-600">
          {items.map((i) => (
            <li key={i}>{i}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
