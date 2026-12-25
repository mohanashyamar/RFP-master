import { Link } from 'react-router-dom'
import { STUDIO_TITLE } from '../studio/copy'

const TermsPage = () => (
  <div className="min-h-screen bg-slate-50 px-4 py-12 text-slate-800">
    <div className="mx-auto max-w-3xl rounded-2xl border border-slate-200 bg-white p-8 shadow-sm sm:p-10">
      <div className="flex items-center justify-between border-b border-slate-100 pb-4">
        <span className="text-sm font-semibold text-indigo-600">{STUDIO_TITLE}</span>
        <div className="flex gap-4 text-xs font-medium text-slate-600">
          <Link to="/privacy" className="hover:text-indigo-700 hover:underline">
            Privacy Policy
          </Link>
          <Link to="/login" className="hover:text-indigo-700 hover:underline">
            Sign in
          </Link>
          <Link to="/signup" className="hover:text-indigo-700 hover:underline">
            Sign up
          </Link>
        </div>
      </div>

      <h1 className="mt-6 text-2xl font-bold text-slate-900">Terms of Service</h1>
      <p className="mt-1 text-xs text-slate-500">Effective date: December 25, 2026 (Version 2026-12-25)</p>

      <div className="mt-6 space-y-5 text-sm leading-relaxed text-slate-700">
        <section>
          <h2 className="text-base font-semibold text-slate-900">1. Acceptance of Terms</h2>
          <p className="mt-1">
            By creating an account or accessing {STUDIO_TITLE}, you agree to these Terms of Service
            and our{' '}
            <Link to="/privacy" className="font-medium text-indigo-600 hover:underline">
              Privacy Policy
            </Link>
            . If you use {STUDIO_TITLE} on behalf of an organization, you represent that you have
            authority to bind that organization.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-900">2. Accounts and Security</h2>
          <p className="mt-1">
            You are responsible for maintaining the confidentiality of your credentials, social
            sign-in links, and multi-factor authentication devices, and for all activity that occurs
            under your account or organization workspace. Notify your administrator promptly if you
            suspect unauthorized access.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-900">3. Customer Content &amp; Workspaces</h2>
          <p className="mt-1">
            You retain ownership of all documents, knowledge bases, prompts, and outputs you upload
            or generate in your workspaces. You grant {STUDIO_TITLE} permission to process and index
            your content solely as necessary to provide retrieval, search, and application features
            within your isolated workspace.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-900">4. Acceptable Use</h2>
          <p className="mt-1">
            You agree not to misuse {STUDIO_TITLE}, attempt unauthorized access to other tenants or
            infrastructure, upload unlawful or malicious material, or circumvent rate limits and
            security controls.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-900">5. Availability and Changes</h2>
          <p className="mt-1">
            We may update {STUDIO_TITLE} and these Terms from time to time. Material changes will be
            reflected by an updated version date on this page. Continued use after updates take
            effect constitutes acceptance of the revised Terms.
          </p>
        </section>
      </div>
    </div>
  </div>
)

export default TermsPage
