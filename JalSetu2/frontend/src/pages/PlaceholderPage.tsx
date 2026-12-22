interface PlaceholderPageProps {
  title: string;
  description: string;
}

export function PlaceholderPage({ title, description }: PlaceholderPageProps) {
  return (
    <section className="page">
      <h1>{title}</h1>
      <div className="empty-card">
        <p>{description}</p>
        <p className="muted">Coming in a later step.</p>
      </div>
    </section>
  );
}
