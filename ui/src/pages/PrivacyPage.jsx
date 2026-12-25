import { Link } from 'react-router-dom'
import { STUDIO_TITLE } from '../studio/copy'

const PrivacyPage = () => (
  <div className="min-h-screen bg-slate-50 px-4 py-12 text-slate-800">
    <div className="mx-auto max-w-3xl rounded-2xl border border-slate-200 bg-white p-8 shadow-sm sm:p-10">
      <div className="flex items-center justify-between border-b border-slate-100 pb-4">
        <span className="text-sm font-semibold text-indigo-600">{STUDIO_TITLE}</span>
        <div className="flex gap-4 text-xs font-medium text-slate-600">
          <Link to="/terms" className="hover:text-indigo-700 hover:underline">
            Terms of Service
          </Link>
          <Link to="/login" className="hover:text-indigo-700 hover:underline">
            Sign in
          </Link>
          <Link to="/signup" className="hover:text-indigo-700 hover:underline">
            Sign up
          </Link>
        </div>
      </div>

      <h1 className="mt-6 text-2xl font-bold text-slate-900">Privacy Policy</h1>
      <p className="mt-1 text-xs text-slate-500">Effective date: December 25, 2026 (Version 2026-12-25)</p>

      <div className="mt-6 space-y-5 text-sm leading-relaxed text-slate-700">
        <section>
          <h2 className="text-base font-semibold text-slate-900">1. Information We Collect</h2>
          <p className="mt-1">
            When you create an account or sign in to {STUDIO_TITLE}, we collect your name, email
            address, workspace metadata, and authentication records (including password hashes,
            multi-factor enrollment status, and consent timestamps).
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-900">2. Social Sign-In &amp; Enterprise SSO</h2>
          <p className="mt-1">
            If you choose to sign in with Google, GitHub, Microsoft, Apple, or your organization&apos;s
            SSO provider, we receive only the basic identity claims required to authenticate you
            (provider subject identifier, verified email address, and display name). We do not
            request or store unrelated social account data.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-900">3. How We Use Information</h2>
          <p className="mt-1">
            We use your information strictly to authenticate your sessions, isolate your
            organization workspaces, send transactional security emails (verification codes,
            password resets, and workspace invitations), and maintain audit logs for security.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-900">4. Data Isolation &amp; Security</h2>
          <p className="mt-1">
            Workspaces are logically isolated with row-level security controls. Passwords are
            hashed with modern one-way algorithms, one-time codes are HMAC-hashed and expire
            automatically, and authentication tokens are short-lived.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-900">5. Your Choices &amp; Retention</h2>
          <p className="mt-1">
            You may unlink connected social providers, update your account settings, or request
            account and workspace deletion through your organization administrator.
          </p>
        </section>
      </div>
    </div>
  </div>
)

export default PrivacyPage
