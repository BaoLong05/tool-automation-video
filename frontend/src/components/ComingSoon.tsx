import { Card, Empty, PageHeader } from "./ui";

export default function ComingSoon({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="space-y-6">
      <PageHeader title={title} />
      <Card>
        <Empty mood="relaxed" title="Trang này chưa làm xong">
          <p>Sau này bạn sẽ làm được ở đây:</p>
          <ul className="mt-2 space-y-1">
            {items.map((i) => (
              <li key={i}>{i}</li>
            ))}
          </ul>
        </Empty>
      </Card>
    </div>
  );
}
