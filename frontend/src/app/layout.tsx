import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "StreamSight — Real-Time Cloud Observability Platform",
  description:
    "Unified observability dashboard for logs, metrics, distributed traces, pipeline health, and data quality powered by ClickHouse and FastAPI.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-obsidian text-slate-200 antialiased">
        {children}
      </body>
    </html>
  );
}
