import type { MetadataRoute } from "next";

// The landing page is for search engines; everything behind sign-in is not.
export default function robots(): MetadataRoute.Robots {
  const disallow = ["/overview", "/services", "/vulnerabilities", "/remediation", "/clusters", "/settings", "/api/"];
  return { rules: { userAgent: "*", allow: "/", disallow } };
}
