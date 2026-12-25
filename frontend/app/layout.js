import "./globals.css";

export const metadata = {
  title: "CampusBook",
  description: "Bundle bookings for department labs and equipment",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
