import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "清单计价",
  description: "打开广联达 GBQ6 和 GBQ7 工程，编制清单、套定额组价、导出 Excel 并按原格式保存。",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="zh-CN" className="h-full antialiased">
      <body className="min-h-full">{children}</body>
    </html>
  );
}
