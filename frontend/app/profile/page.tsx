"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

type EducationEntry = {
  degree: string;
  institution: string;
  field_of_study?: string | null;
  start_year?: number | null;
  end_year?: number | null;
};

type ExperienceEntry = {
  title: string;
  company: string;
  start_date?: string | null;
  end_date?: string | null;
  description?: string | null;
};

type ProjectEntry = {
  name: string;
  description?: string | null;
  technologies: string[];
  url?: string | null;
};

type Seniority = "intern" | "fresh_graduate" | "junior" | "entry_level" | "mid_level" | "senior";
type RemotePreference = "remote_only" | "hybrid" | "onsite" | "no_preference";
type CandidateExperienceLevel = "no_experience" | "0-1" | "1-2" | "2-3" | "3+" | "any";

type CandidateProfile = {
  id: number;
  education: EducationEntry[];
  skills: string[];
  experience: ExperienceEntry[];
  projects: ProjectEntry[];
  preferred_roles: string[];
  preferred_locations: string[];
  seniority: Seniority | null;
  experience_level: CandidateExperienceLevel | null;
  remote_preference: RemotePreference;
  salary_expectation_min: number | null;
  salary_expectation_max: number | null;
  salary_currency: string | null;
  updated_at: string;
};

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const SENIORITY_OPTIONS: { value: Seniority | ""; label: string }[] = [
  { value: "", label: "Not set" },
  { value: "intern", label: "Intern" },
  { value: "fresh_graduate", label: "Fresh graduate" },
  { value: "junior", label: "Junior" },
  { value: "entry_level", label: "Entry level" },
  { value: "mid_level", label: "Mid level" },
  { value: "senior", label: "Senior" },
];

// Distinct from SENIORITY_OPTIONS above: seniority is the kind of
// role being looked for, this is how much professional experience the
// candidate actually has - used to judge job-side years-of-experience
// requirements (see app.matching.scoring.compute_experience_compatibility).
const EXPERIENCE_LEVEL_OPTIONS: { value: CandidateExperienceLevel | ""; label: string }[] = [
  { value: "", label: "Not set" },
  { value: "no_experience", label: "Fresh graduate / no professional experience" },
  { value: "0-1", label: "0-1 years" },
  { value: "1-2", label: "1-2 years" },
  { value: "2-3", label: "2-3 years" },
  { value: "3+", label: "3+ years" },
  { value: "any", label: "Any experience level" },
];

const REMOTE_PREFERENCE_OPTIONS: { value: RemotePreference; label: string }[] = [
  { value: "no_preference", label: "No preference" },
  { value: "remote_only", label: "Remote only" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "Onsite" },
];

function csvToList(value: string): string[] {
  return value
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export default function ProfilePage() {
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const [skillsInput, setSkillsInput] = useState("");
  const [rolesInput, setRolesInput] = useState("");
  const [locationsInput, setLocationsInput] = useState("");
  const [seniority, setSeniority] = useState<Seniority | "">("");
  const [experienceLevel, setExperienceLevel] = useState<CandidateExperienceLevel | "">("");
  const [remotePreference, setRemotePreference] = useState<RemotePreference>("no_preference");
  const [salaryMin, setSalaryMin] = useState("");
  const [salaryMax, setSalaryMax] = useState("");
  const [salaryCurrency, setSalaryCurrency] = useState("");
  const [education, setEducation] = useState<EducationEntry[]>([]);
  const [experience, setExperience] = useState<ExperienceEntry[]>([]);
  const [projects, setProjects] = useState<ProjectEntry[]>([]);

  const applyProfile = useCallback((data: CandidateProfile) => {
    setProfile(data);
    setSkillsInput(data.skills.join(", "));
    setRolesInput(data.preferred_roles.join(", "));
    setLocationsInput(data.preferred_locations.join(", "));
    setSeniority(data.seniority ?? "");
    setExperienceLevel(data.experience_level ?? "");
    setRemotePreference(data.remote_preference);
    setSalaryMin(data.salary_expectation_min != null ? String(data.salary_expectation_min) : "");
    setSalaryMax(data.salary_expectation_max != null ? String(data.salary_expectation_max) : "");
    setSalaryCurrency(data.salary_currency ?? "");
    setEducation(data.education);
    setExperience(data.experience);
    setProjects(data.projects);
  }, []);

  useEffect(() => {
    fetch(`${API_URL}/profile`)
      .then((res) => res.json())
      .then((data: CandidateProfile) => applyProfile(data))
      .catch((err) => setError(String(err)));
  }, [applyProfile]);

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const payload = {
        skills: csvToList(skillsInput),
        preferred_roles: csvToList(rolesInput),
        preferred_locations: csvToList(locationsInput),
        seniority: seniority || null,
        experience_level: experienceLevel || null,
        remote_preference: remotePreference,
        salary_expectation_min: salaryMin ? Number(salaryMin) : null,
        salary_expectation_max: salaryMax ? Number(salaryMax) : null,
        salary_currency: salaryCurrency || null,
        education,
        experience,
        projects,
      };
      const res = await fetch(`${API_URL}/profile`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        throw new Error(`Save failed with status ${res.status}`);
      }
      const data: CandidateProfile = await res.json();
      applyProfile(data);
      setSavedAt(new Date().toLocaleTimeString());
    } catch (err) {
      setError(String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 p-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold">Candidate Profile</h1>
          <p className="text-slate-500">
            Used only for job matching. Nothing here is ever invented — leave a field blank if it doesn&apos;t
            apply to you.
          </p>
        </div>
        <Link href="/" className="text-sm text-slate-600 hover:underline">
          ← Back to jobs
        </Link>
      </div>

      {error && <p className="text-red-600">{error}</p>}

      {!profile ? (
        <p className="text-slate-400">Loading…</p>
      ) : (
        <div className="flex flex-col gap-6">
          <Section title="Skills & Preferences">
            <Field label="Skills (comma-separated)">
              <input
                className="input"
                value={skillsInput}
                onChange={(e) => setSkillsInput(e.target.value)}
                placeholder="python, react, sql"
              />
            </Field>
            <Field label="Preferred roles (comma-separated)">
              <input
                className="input"
                value={rolesInput}
                onChange={(e) => setRolesInput(e.target.value)}
                placeholder="software engineer, backend developer"
              />
            </Field>
            <Field label="Preferred locations (comma-separated)">
              <input
                className="input"
                value={locationsInput}
                onChange={(e) => setLocationsInput(e.target.value)}
                placeholder="Islamabad, Lahore, Remote"
              />
            </Field>
            <div className="grid grid-cols-2 gap-4">
              <Field label="Seniority">
                <select
                  className="input"
                  value={seniority}
                  onChange={(e) => setSeniority(e.target.value as Seniority | "")}
                >
                  {SENIORITY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Your experience level">
                <select
                  className="input"
                  value={experienceLevel}
                  onChange={(e) => setExperienceLevel(e.target.value as CandidateExperienceLevel | "")}
                >
                  {EXPERIENCE_LEVEL_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Remote preference">
                <select
                  className="input"
                  value={remotePreference}
                  onChange={(e) => setRemotePreference(e.target.value as RemotePreference)}
                >
                  {REMOTE_PREFERENCE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div className="grid grid-cols-3 gap-4">
              <Field label="Salary min">
                <input
                  className="input"
                  type="number"
                  value={salaryMin}
                  onChange={(e) => setSalaryMin(e.target.value)}
                />
              </Field>
              <Field label="Salary max">
                <input
                  className="input"
                  type="number"
                  value={salaryMax}
                  onChange={(e) => setSalaryMax(e.target.value)}
                />
              </Field>
              <Field label="Currency">
                <input
                  className="input"
                  value={salaryCurrency}
                  onChange={(e) => setSalaryCurrency(e.target.value)}
                  placeholder="PKR"
                />
              </Field>
            </div>
          </Section>

          <Section title="Education">
            {education.map((entry, idx) => (
              <div key={idx} className="grid grid-cols-5 gap-2 rounded border border-slate-200 p-3">
                <input
                  className="input col-span-2"
                  placeholder="Degree"
                  value={entry.degree}
                  onChange={(e) =>
                    setEducation(education.map((x, i) => (i === idx ? { ...x, degree: e.target.value } : x)))
                  }
                />
                <input
                  className="input col-span-2"
                  placeholder="Institution"
                  value={entry.institution}
                  onChange={(e) =>
                    setEducation(education.map((x, i) => (i === idx ? { ...x, institution: e.target.value } : x)))
                  }
                />
                <button className="text-xs text-red-600" onClick={() => setEducation(education.filter((_, i) => i !== idx))}>
                  Remove
                </button>
              </div>
            ))}
            <button
              className="self-start text-sm text-slate-600 hover:underline"
              onClick={() => setEducation([...education, { degree: "", institution: "" }])}
            >
              + Add education
            </button>
          </Section>

          <Section title="Experience">
            {experience.map((entry, idx) => (
              <div key={idx} className="grid grid-cols-5 gap-2 rounded border border-slate-200 p-3">
                <input
                  className="input col-span-2"
                  placeholder="Title"
                  value={entry.title}
                  onChange={(e) =>
                    setExperience(experience.map((x, i) => (i === idx ? { ...x, title: e.target.value } : x)))
                  }
                />
                <input
                  className="input col-span-2"
                  placeholder="Company"
                  value={entry.company}
                  onChange={(e) =>
                    setExperience(experience.map((x, i) => (i === idx ? { ...x, company: e.target.value } : x)))
                  }
                />
                <button
                  className="text-xs text-red-600"
                  onClick={() => setExperience(experience.filter((_, i) => i !== idx))}
                >
                  Remove
                </button>
              </div>
            ))}
            <button
              className="self-start text-sm text-slate-600 hover:underline"
              onClick={() => setExperience([...experience, { title: "", company: "" }])}
            >
              + Add experience
            </button>
          </Section>

          <Section title="Projects">
            {projects.map((entry, idx) => (
              <div key={idx} className="grid grid-cols-5 gap-2 rounded border border-slate-200 p-3">
                <input
                  className="input col-span-2"
                  placeholder="Project name"
                  value={entry.name}
                  onChange={(e) =>
                    setProjects(projects.map((x, i) => (i === idx ? { ...x, name: e.target.value } : x)))
                  }
                />
                <input
                  className="input col-span-2"
                  placeholder="Technologies (comma-separated)"
                  value={entry.technologies.join(", ")}
                  onChange={(e) =>
                    setProjects(
                      projects.map((x, i) => (i === idx ? { ...x, technologies: csvToList(e.target.value) } : x))
                    )
                  }
                />
                <button className="text-xs text-red-600" onClick={() => setProjects(projects.filter((_, i) => i !== idx))}>
                  Remove
                </button>
              </div>
            ))}
            <button
              className="self-start text-sm text-slate-600 hover:underline"
              onClick={() => setProjects([...projects, { name: "", technologies: [] }])}
            >
              + Add project
            </button>
          </Section>

          <div className="flex items-center gap-3">
            <button
              onClick={save}
              disabled={saving}
              className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-50"
            >
              {saving ? "Saving…" : "Save profile"}
            </button>
            {savedAt && <span className="text-xs text-slate-400">Saved at {savedAt}</span>}
          </div>
        </div>
      )}

      <style jsx global>{`
        .input {
          border: 1px solid #e2e8f0;
          border-radius: 0.375rem;
          padding: 0.5rem;
          font-size: 0.875rem;
          width: 100%;
        }
      `}</style>
    </main>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-sm font-semibold text-slate-600">{title}</h2>
      {children}
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-sm text-slate-600">
      {label}
      {children}
    </label>
  );
}
