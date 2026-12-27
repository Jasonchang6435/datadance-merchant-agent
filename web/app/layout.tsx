import type { ReactNode } from "react";
import "./style.css";

export const metadata = {title: "DataDance Merchant Agent", description: "Read-only merchant workbench",
  icons: {icon: "/ddc.png", apple: "/ddc.png"}};
export default function Layout({children}: {children: ReactNode}) {
  return <html lang="zh-CN"><body>{children}</body></html>;
}
