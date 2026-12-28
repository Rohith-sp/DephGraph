import { AuthForm } from "@/components/layout/AuthForm";

// Reached from the emailed link: /auth/callback has already signed the user in.
export default function ResetPasswordPage() {
  return <AuthForm mode="reset" />;
}
