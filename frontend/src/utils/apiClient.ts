import type {
  AssessmentQuestion,
  AssessmentRecord,
  ConceptExplainResponse,
  ConceptNode,
  DashboardMetrics,
  DetectedMaterialAnalysis,
  DifficultyLevel,
  MaterialDetail,
  MaterialExtractionMeta,
  PlansCatalog,
  Subject,
  SubscriptionStatus,
  SupportedLanguage,
  TutorMessage,
  TutorMode,
  VoiceCapabilities,
} from '../types/learning';

// Configurable Python FastAPI backend base URL (defaults to same-origin / Vite proxy in dev)
const RAW_API_BASE =
  (import.meta as { env?: Record<string, string> }).env?.VITE_API_BASE_URL ?? '';
export const API_BASE_URL = RAW_API_BASE.replace(/\/+$/, '');

function buildApiUrl(path: string): string {
  if (!API_BASE_URL || /^https?:\/\//i.test(path)) return path;
  return `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
}

let memoryBearerToken: string | null = null;

export function setAuthToken(token: string | null): void {
  memoryBearerToken = token;
}

async function requestJson<TResponse>(
  url: string,
  options: { method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'; body?: unknown } = {}
): Promise<TResponse> {
  const headers: Record<string, string> = {
    'X-Requested-With': 'ConceptBridgeAI',
  };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (memoryBearerToken) {
    headers.Authorization = `Bearer ${memoryBearerToken}`;
  }

  const response = await fetch(buildApiUrl(url), {
    method: options.method ?? 'GET',
    credentials: 'include',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message =
      typeof data?.detail === 'string'
        ? data.detail
        : typeof data?.error === 'string'
          ? data.error
          : `Request failed with status ${response.status}`;
    throw new Error(message);
  }
  return data as TResponse;
}

export interface ApiAuthUser {
  id: string;
  name: string;
  email: string;
  isDemo: boolean;
  preferredLanguage?: SupportedLanguage | null;
  languageOnboarded?: boolean;
  createdAt: string;
}

export async function fetchCurrentSession(): Promise<{
  user: ApiAuthUser;
  subjects: Subject[];
  subscription?: SubscriptionStatus | null;
} | null> {
  try {
    const res = await requestJson<{
      user: ApiAuthUser | null;
      subjects: Subject[];
      subscription?: SubscriptionStatus | null;
    }>('/api/auth/me');
    if (!res?.user) return null;
    return {
      user: res.user,
      subjects: Array.isArray(res.subjects) ? res.subjects : [],
      subscription: res.subscription ?? null,
    };
  } catch {
    return null;
  }
}

export async function registerAccount(payload: {
  name: string;
  email: string;
  password: string;
  rememberMe: boolean;
}): Promise<{ user: ApiAuthUser; subjects: Subject[]; subscription?: SubscriptionStatus | null }> {
  const res = await requestJson<{
    user: ApiAuthUser;
    token?: string;
    access_token?: string;
    subjects: Subject[];
    subscription?: SubscriptionStatus | null;
  }>('/api/auth/register', { method: 'POST', body: payload });
  const tok = res.token ?? res.access_token;
  if (tok) setAuthToken(tok);
  return {
    user: res.user,
    subjects: Array.isArray(res.subjects) ? res.subjects : [],
    subscription: res.subscription ?? null,
  };
}

export async function loginAccount(payload: {
  email: string;
  password: string;
  rememberMe: boolean;
}): Promise<{ user: ApiAuthUser; subjects: Subject[]; subscription?: SubscriptionStatus | null }> {
  const res = await requestJson<{
    user: ApiAuthUser;
    token?: string;
    access_token?: string;
    subjects: Subject[];
    subscription?: SubscriptionStatus | null;
  }>('/api/auth/login', { method: 'POST', body: payload });
  const tok = res.token ?? res.access_token;
  if (tok) setAuthToken(tok);
  return {
    user: res.user,
    subjects: Array.isArray(res.subjects) ? res.subjects : [],
    subscription: res.subscription ?? null,
  };
}

export async function loginDemoAccount(): Promise<{
  user: ApiAuthUser;
  subjects: Subject[];
  subscription?: SubscriptionStatus | null;
}> {
  const res = await requestJson<{
    user: ApiAuthUser;
    token?: string;
    access_token?: string;
    subjects: Subject[];
    subscription?: SubscriptionStatus | null;
  }>('/api/auth/demo', { method: 'POST', body: {} });
  const tok = res.token ?? res.access_token;
  if (tok) setAuthToken(tok);
  return {
    user: res.user,
    subjects: Array.isArray(res.subjects) ? res.subjects : [],
    subscription: res.subscription ?? null,
  };
}

export async function logoutAccount(): Promise<void> {
  try {
    await requestJson('/api/auth/logout', { method: 'POST', body: {} });
  } finally {
    setAuthToken(null);
  }
}

export async function forgotPasswordApi(email: string): Promise<{
  ok: boolean;
  recoveryConfigured: boolean;
  message: string;
}> {
  return requestJson<{ ok: boolean; recoveryConfigured: boolean; message: string }>(
    '/api/auth/forgot-password',
    {
      method: 'POST',
      body: { email },
    }
  );
}

export async function updateStudentLanguageApi(language: SupportedLanguage): Promise<ApiAuthUser> {
  const res = await requestJson<{ user: ApiAuthUser }>('/api/auth/language', {
    method: 'PUT',
    body: { language },
  });
  return res.user;
}

export async function createSubjectApi(payload: {
  name: string;
  category: string;
  level: string;
  description: string;
}): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>('/api/subjects', {
    method: 'POST',
    body: payload,
  });
  return res.subject;
}

export async function updateSubjectApi(
  subjectId: string,
  patch: { name?: string; category?: string; level?: string; description?: string }
): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>(`/api/subjects/${subjectId}`, {
    method: 'PATCH',
    body: patch,
  });
  return res.subject;
}

export async function deleteSubjectApi(subjectId: string): Promise<void> {
  await requestJson(`/api/subjects/${subjectId}`, { method: 'DELETE' });
}

export async function fetchSubjectsApi(): Promise<Subject[]> {
  const res = await requestJson<{ subjects?: Subject[] }>('/api/subjects');
  return Array.isArray(res?.subjects) ? res.subjects : [];
}

export async function deleteMaterialApi(subjectId: string, materialId: string): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>(
    `/api/subjects/${subjectId}/materials/${materialId}`,
    { method: 'DELETE' }
  );
  return res.subject;
}

export async function fetchMaterialDetailApi(
  subjectId: string,
  materialId: string
): Promise<MaterialDetail> {
  const res = await requestJson<{ material: MaterialDetail }>(
    `/api/subjects/${subjectId}/materials/${materialId}`
  );
  if (!res?.material) {
    throw new Error('Material details were not returned by the server.');
  }
  return res.material;
}

export async function replaceMaterialApi(
  subjectId: string,
  materialId: string,
  payload: {
    fileName: string;
    mimeType: string;
    base64Data?: string;
    textContent?: string;
  }
): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>(
    `/api/subjects/${subjectId}/materials/${materialId}/replace`,
    { method: 'POST', body: payload }
  );
  return res.subject;
}

export async function reprocessMaterialApi(
  subjectId: string,
  materialId: string
): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>(
    `/api/subjects/${subjectId}/materials/${materialId}/reprocess`,
    { method: 'POST', body: {} }
  );
  return res.subject;
}

export async function addConceptApi(
  subjectId: string,
  concept: {
    name: string;
    topic: string;
    summary: string;
    difficulty: DifficultyLevel;
    prerequisites: string[];
  }
): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>(`/api/subjects/${subjectId}/concepts`, {
    method: 'POST',
    body: concept,
  });
  return res.subject;
}

export async function updateConceptProgressApi(
  subjectId: string,
  conceptId: string,
  patch: {
    mastery: number;
    status: ConceptNode['status'];
    lastReviewedAt?: string;
    nextRevisionAt?: string;
    incrementPractice?: boolean;
    action?: 'studied' | 'completed' | 'rescheduled' | 'practice';
    note?: string;
  }
): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>(
    `/api/subjects/${subjectId}/concepts/${conceptId}`,
    {
      method: 'PATCH',
      body: patch,
    }
  );
  return res.subject;
}

export async function applyAutoScheduleApi(
  updates: Array<{ subjectId: string; conceptId: string; nextRevisionAt: string }>
): Promise<void> {
  await requestJson('/api/revision/auto-schedule', {
    method: 'POST',
    body: { updates },
  });
}

export async function rescheduleRevisionApi(payload: {
  subjectId: string;
  conceptId: string;
  nextRevisionAt: string;
  note?: string;
}): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>('/api/revision/reschedule', {
    method: 'POST',
    body: payload,
  });
  return res.subject;
}

export async function fetchDashboardMetricsApi(): Promise<DashboardMetrics> {
  return requestJson<DashboardMetrics>('/api/dashboard/metrics');
}

export async function analyzeStudyMaterial(payload: {
  fileName: string;
  mimeType: string;
  base64Data?: string;
  textContent?: string;
  existingSubjectNames: string[];
}): Promise<{
  analysis: DetectedMaterialAnalysis;
  extractionMeta: MaterialExtractionMeta;
}> {
  const res = await requestJson<{
    analysis?: Partial<DetectedMaterialAnalysis>;
    extractionMeta?: MaterialExtractionMeta;
  }>('/api/materials/analyze', { method: 'POST', body: payload });

  const a = res?.analysis ?? {};
  const uncertain = Boolean(a.isUncertainSubject) || !a.detectedSubject?.trim();

  const analysis: DetectedMaterialAnalysis = {
    detectedSubject: uncertain ? '' : a.detectedSubject!.trim(),
    isUncertainSubject: uncertain,
    suggestedCategory:
      typeof a.suggestedCategory === 'string' && a.suggestedCategory.trim()
        ? a.suggestedCategory.trim()
        : 'Independent Learning',
    suggestedLevel:
      typeof a.suggestedLevel === 'string' && a.suggestedLevel.trim()
        ? a.suggestedLevel.trim()
        : 'Undergraduate',
    pedagogyFocus: typeof a.pedagogyFocus === 'string' ? a.pedagogyFocus : '',
    documentSummary: typeof a.documentSummary === 'string' ? a.documentSummary : '',
    sourceFormat: typeof a.sourceFormat === 'string' ? a.sourceFormat : undefined,
    unitLabel: a.unitLabel === 'slide' ? 'slide' : 'page',
    chapters: Array.isArray(a.chapters) ? a.chapters : [],
    concepts: Array.isArray(a.concepts) ? a.concepts : [],
  };

  if (!res?.extractionMeta) {
    throw new Error('Server did not return material extraction metadata.');
  }

  return {
    analysis,
    extractionMeta: res.extractionMeta,
  };
}

export async function confirmMaterialSave(payload: {
  targetMode: 'existing' | 'new';
  existingSubjectId?: string;
  customSubjectName: string;
  customCategory: string;
  customLevel: string;
  fileName: string;
  fileHash: string;
  mimeType: string;
  extractedText: string;
  rawExcerpt: string;
  pageCount: number;
  totalChars: number;
  isScanned: boolean;
  base64Data?: string;
  analysis: DetectedMaterialAnalysis;
}): Promise<Subject> {
  const res = await requestJson<{ subject: Subject }>('/api/materials/confirm', {
    method: 'POST',
    body: payload,
  });
  return res.subject;
}

export async function sendTutorMessage(payload: {
  subjectId?: string;
  subjectName: string;
  category: string;
  level: string;
  pedagogyFocus: string;
  mode: TutorMode;
  conceptId?: string;
  conceptName?: string;
  conceptSummary?: string;
  materialsSummary?: string;
  gapsSummary?: string;
  language?: SupportedLanguage;
  history: TutorMessage[];
  message: string;
}): Promise<{
  reply: string;
  userMessage?: TutorMessage;
  assistantMessage?: TutorMessage;
}> {
  const res = await requestJson<{
    reply?: string;
    userMessage?: TutorMessage;
    assistantMessage?: TutorMessage;
  }>('/api/tutor', { method: 'POST', body: payload });

  if (typeof res?.reply !== 'string' || !res.reply.trim()) {
    throw new Error('The AI tutor returned an empty response.');
  }
  return {
    reply: res.reply,
    userMessage: res.userMessage,
    assistantMessage: res.assistantMessage,
  };
}

export async function explainConceptApi(
  conceptId: string,
  payload: {
    style?: string;
    target_difficulty?: 'Beginner' | 'Intermediate' | 'Advanced';
    language?: SupportedLanguage;
  }
): Promise<ConceptExplainResponse> {
  return requestJson<ConceptExplainResponse>(`/api/concepts/${conceptId}/explain`, {
    method: 'POST',
    body: {
      style: payload.style || 'Simple Explanation',
      target_difficulty: payload.target_difficulty,
      language: payload.language,
    },
  });
}

export async function generateSubjectAssessment(payload: {
  subjectId?: string;
  subjectName: string;
  category: string;
  level: string;
  concepts: ConceptNode[];
  documentId?: string;
  chapterId?: string;
  conceptId?: string;
  language?: SupportedLanguage;
  materialSummary?: string;
  count?: number;
}): Promise<{
  id?: string;
  title: string;
  questions: Array<AssessmentQuestion>;
}> {
  const res = await requestJson<{
    assessment?: {
      id?: string;
      title?: string;
      questions?: Array<AssessmentQuestion>;
    };
  }>('/api/assessments/generate', { method: 'POST', body: payload });

  const questions = Array.isArray(res?.assessment?.questions) ? res.assessment.questions : [];
  if (questions.length === 0) {
    throw new Error('No assessment questions were generated. Please retry.');
  }

  return {
    id: res?.assessment?.id,
    title: res?.assessment?.title || `${payload.subjectName} Assessment`,
    questions,
  };
}

export async function submitSubjectAssessment(payload: {
  subjectId: string;
  assessmentId: string;
  title: string;
  documentId?: string;
  questions: AssessmentQuestion[];
  answers: Record<string, number>;
  timeTakenSeconds?: number;
}): Promise<{
  assessment: AssessmentRecord;
  subject: Subject;
}> {
  return requestJson<{ assessment: AssessmentRecord; subject: Subject }>(
    '/api/assessments/submit',
    { method: 'POST', body: payload }
  );
}

export async function fetchCompletedAssessmentsApi(
  subjectId?: string
): Promise<AssessmentRecord[]> {
  const qs = subjectId ? `?subjectId=${encodeURIComponent(subjectId)}` : '';
  const res = await requestJson<{ assessments?: AssessmentRecord[] }>(`/api/assessments${qs}`);
  return Array.isArray(res?.assessments) ? res.assessments : [];
}

export async function fetchAssessmentReviewApi(
  assessmentId: string
): Promise<AssessmentRecord> {
  const res = await requestJson<{ assessment: AssessmentRecord }>(
    `/api/assessments/${encodeURIComponent(assessmentId)}/review`
  );
  if (!res?.assessment) {
    throw new Error('Assessment review data was not returned.');
  }
  return res.assessment;
}

export async function fetchSubscriptionPlansApi(): Promise<PlansCatalog> {
  return requestJson<PlansCatalog>('/api/subscription/plans');
}

export async function fetchSubscriptionStatusApi(): Promise<SubscriptionStatus> {
  return requestJson<SubscriptionStatus>('/api/subscription/status');
}

export async function createCheckoutOrderApi(payload: {
  planCode: 'student_basic' | 'student_pro';
  billingName?: string;
  billingEmail?: string;
  billingAddress?: string;
  billingState?: string;
  billingPincode?: string;
}): Promise<import('../types/learning').CheckoutOrderPayload> {
  return requestJson('/api/subscription/checkout', {
    method: 'POST',
    body: payload,
  });
}

export async function getCheckoutOrderStatusApi(
  orderId: string
): Promise<import('../types/learning').OrderStatusResponse> {
  return requestJson(`/api/subscription/orders/${encodeURIComponent(orderId)}`);
}

export async function cancelCheckoutOrderApi(orderId: string): Promise<{
  ok: boolean;
  orderId: string;
  orderStatus: string;
  subscription: SubscriptionStatus;
}> {
  return requestJson(`/api/subscription/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: 'POST',
  });
}

export async function recordCheckoutFailureApi(
  orderId: string,
  reason = '',
  paymentId = ''
): Promise<{
  ok: boolean;
  orderId: string;
  orderStatus: string;
  failureReason: string;
  subscription: SubscriptionStatus;
}> {
  return requestJson(`/api/subscription/orders/${encodeURIComponent(orderId)}/fail`, {
    method: 'POST',
    body: { reason, paymentId },
  });
}

export async function verifyPaymentApi(payload: {
  orderId: string;
  paymentId?: string;
  signature?: string;
  simulateFailureReason?: string;
  useSandboxAutoSign?: boolean;
}): Promise<{ ok: boolean; subscription: SubscriptionStatus }> {
  return requestJson('/api/subscription/verify', {
    method: 'POST',
    body: payload,
  });
}

export async function cancelSubscriptionApi(
  reason = ''
): Promise<{ ok: boolean; subscription: SubscriptionStatus }> {
  return requestJson('/api/subscription/cancel', {
    method: 'POST',
    body: { reason },
  });
}

export async function fetchVoiceCapabilitiesApi(): Promise<VoiceCapabilities> {
  return requestJson<VoiceCapabilities>('/api/voice/capabilities');
}

export async function synthesizeVoiceTtsApi(
  text: string,
  language: SupportedLanguage,
  voice?: string
): Promise<{
  blob: Blob;
  language: string;
  voice: string;
  audioFormat: string;
}> {
  const headers: Record<string, string> = {
    'X-Requested-With': 'ConceptBridgeAI',
    'Content-Type': 'application/json',
  };
  if (memoryBearerToken) {
    headers.Authorization = `Bearer ${memoryBearerToken}`;
  }
  const resp = await fetch(buildApiUrl('/api/voice/synthesize'), {
    method: 'POST',
    credentials: 'include',
    headers,
    body: JSON.stringify({ text, language, voice }),
  });
  if (!resp.ok) {
    const data = await resp.json().catch(() => ({}));
    throw new Error(
      typeof data?.detail === 'string'
        ? data.detail
        : `TTS synthesis failed (${resp.status}).`
    );
  }
  const blob = await resp.blob();
  return {
    blob,
    language: resp.headers.get('X-ConceptBridge-Language') || language,
    voice: resp.headers.get('X-ConceptBridge-Voice') || voice || 'server-tts',
    audioFormat: resp.headers.get('X-ConceptBridge-Audio-Format') || 'mp3',
  };
}
