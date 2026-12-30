// Shared types mirroring the FastAPI response schemas (app/schemas.py).
// Kept in one place so the job/application shapes aren't redefined
// per page and drift out of sync with each other.

export type RemoteEligibility = "worldwide" | "pakistan_eligible" | "region_restricted" | "unknown";

export type JobMatch = {
  overall_score: number;
  skill_score: number;
  role_seniority_score: number;
  location_score: number;
  suitability_score: number;
  matching_skills: string[];
  missing_skills: string[];
  explanation: string;
};

export type ApplicationRecommendation = "apply" | "maybe" | "skip";

export type JobAIEvaluation = {
  status: "succeeded" | "failed";
  model_used: string;
  overall_assessment: string | null;
  matching_skills: string[];
  missing_skills: string[];
  experience_compatibility: string | null;
  location_eligibility: string | null;
  application_recommendation: ApplicationRecommendation | null;
  explanation: string | null;
  error_message: string | null;
};

export type EmploymentType = "full_time" | "part_time" | "contract" | "internship" | "temporary";

export type ExperienceBucket = "no_experience" | "0-1" | "1-2" | "2-3" | "3+" | "unknown";

export const EXPERIENCE_BUCKET_OPTIONS: { value: ExperienceBucket | ""; label: string }[] = [
  { value: "", label: "All experience levels" },
  { value: "no_experience", label: "No experience required" },
  { value: "0-1", label: "0-1 years" },
  { value: "1-2", label: "1-2 years" },
  { value: "2-3", label: "2-3 years" },
  { value: "3+", label: "3+ years" },
  { value: "unknown", label: "Not stated" },
];

// The candidate's own stated experience (CandidateProfile.experience_level) -
// a distinct concept from ExperienceBucket, which is a JOB's required
// years; "any" only makes sense on the candidate side ("no preference").
export type CandidateExperienceLevel = "no_experience" | "0-1" | "1-2" | "2-3" | "3+" | "any";

export const CANDIDATE_EXPERIENCE_LEVEL_OPTIONS: { value: CandidateExperienceLevel | ""; label: string }[] = [
  { value: "", label: "Not set" },
  { value: "no_experience", label: "Fresh graduate / no professional experience" },
  { value: "0-1", label: "0-1 years" },
  { value: "1-2", label: "1-2 years" },
  { value: "2-3", label: "2-3 years" },
  { value: "3+", label: "3+ years" },
  { value: "any", label: "Any experience level" },
];

export type JobRequirements = {
  years_experience_min: number | null;
  years_experience_max: number | null;
  years_experience_text: string | null;
  years_experience_bucket: ExperienceBucket;
  education_requirement: string | null;
  employment_type: EmploymentType | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  sponsorship_note: string | null;
  application_deadline_text: string | null;
  quality_warnings: string[];
};

export type ApplicationStatus =
  | "interested"
  | "to_apply"
  | "applied"
  | "assessment"
  | "interview"
  | "rejected"
  | "offer"
  | "withdrawn";

export type Job = {
  id: number;
  source_name: string;
  is_manual_import: boolean;
  title: string;
  company: string | null;
  location: string | null;
  url: string | null;
  posted_at: string | null;
  discovered_at: string;
  remote_eligibility: RemoteEligibility;
  priority_score: number;
  possible_duplicate: boolean;
  posting_age_days: number | null;
  match: JobMatch | null;
  ai_evaluation: JobAIEvaluation | null;
  requirements: JobRequirements | null;
  application_status: ApplicationStatus | null;
};

export type PaginatedJobs = {
  items: Job[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
};

export type FreshnessTier = "recent" | "extended" | "all";

export type JobSourceOption = { id: number; name: string };

export type JobsSummary = {
  total_jobs: number;
  recent_jobs: number;
  high_match_jobs: number;
  high_match_threshold: number;
  saved_jobs: number;
};

export type ApplicationNote = {
  id: number;
  content: string;
  created_at: string;
  updated_at: string;
};

export type ApplicationStatusHistoryEntry = {
  id: number;
  from_status: ApplicationStatus | null;
  to_status: ApplicationStatus;
  note: string | null;
  changed_at: string;
};

export type JobApplication = {
  id: number;
  job_id: number;
  job: Job;
  status: ApplicationStatus;
  job_url: string | null;
  applied_at: string | null;
  deadline: string | null;
  interview_at: string | null;
  assessment_at: string | null;
  notes: ApplicationNote[];
  status_history: ApplicationStatusHistoryEntry[];
  created_at: string;
  updated_at: string;
};

export type PaginatedApplications = {
  items: JobApplication[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
};

export type ApplicationDashboard = {
  total_saved: number;
  total_applied: number;
  active_interviews: number;
  active_assessments: number;
  offers: number;
  rejections: number;
};

export const APPLICATION_STATUS_OPTIONS: { value: ApplicationStatus; label: string }[] = [
  { value: "interested", label: "Interested" },
  { value: "to_apply", label: "To Apply" },
  { value: "applied", label: "Applied" },
  { value: "assessment", label: "Assessment" },
  { value: "interview", label: "Interview" },
  { value: "rejected", label: "Rejected" },
  { value: "offer", label: "Offer" },
  { value: "withdrawn", label: "Withdrawn" },
];

export type AnalyticsOverview = {
  total_jobs_discovered: number;
  jobs_by_source: { source: string; count: number }[];
  jobs_by_remote_eligibility: { eligibility: string; count: number }[];
  jobs_by_score_bucket: { bucket: string; count: number }[];
  jobs_discovered_over_time: { date: string; count: number }[];
  applications: ApplicationDashboard;
  conversion_rates: {
    saved_to_applied: number | null;
    applied_to_interview: number | null;
    interview_to_offer: number | null;
  };
};

export type JobImportPreview = {
  fetch_succeeded: boolean;
  blocked_reason: string | null;
  extraction_method: string | null;
  title: string | null;
  company: string | null;
  description: string | null;
  location: string | null;
  employment_type: EmploymentType | null;
  posted_at: string | null;
  application_url: string | null;
};

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
