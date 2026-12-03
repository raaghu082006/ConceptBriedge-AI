export type SupportedLanguage = 'english' | 'hindi' | 'kannada';

export type DifficultyLevel = 'foundational' | 'intermediate' | 'advanced';

export type ConceptStatus = 'mastered' | 'in_progress' | 'needs_revision' | 'not_started';

export type TutorMode = 'explain' | 'practice' | 'derivation' | 'revision';

export type AcademicStream =
  | 'Engineering & Technology'
  | 'Science'
  | 'Commerce & Business'
  | 'Arts & Humanities'
  | 'School Education'
  | 'Competitive Exams'
  | 'Professional Certifications'
  | 'Independent Learning'
  | string;

export interface RevisionHistoryEntry {
  timestamp: string;
  action: 'studied' | 'completed' | 'rescheduled' | 'practice' | string;
  mastery: number;
  nextRevisionAt?: string | null;
  note?: string;
}

export interface StudyMaterial {
  id: string;
  title: string;
  fileName: string;
  fileHash?: string;
  mimeType: string;
  sourceFormat?: 'pdf' | 'pptx' | 'ppt' | 'image' | 'text' | string;
  summary: string;
  rawExcerpt: string;
  pageCount?: number;
  totalChars?: number;
  isScanned?: boolean;
  extractionStatus?: 'completed' | 'failed' | 'pending' | 'requires_ocr' | string;
  conceptStatus?: 'completed' | 'failed' | 'pending' | string;
  extractionError?: string | null;
  conceptCount?: number;
  chaptersDetected: string[];
  uploadedAt: string;
}

export interface MaterialDetail extends StudyMaterial {
  subjectId: string;
  subjectName: string;
  extractionStatus: string;
  conceptStatus: string;
  extractionError?: string | null;
  extractedText: string;
  concepts: ConceptNode[];
  extractedAt?: string | null;
}

export interface Chapter {
  id: string;
  title: string;
  order: number;
  topics: string[];
  materialId?: string;
}

export interface ConceptNode {
  id: string;
  documentId?: string | null;
  name: string;
  chapterId?: string;
  topic: string;
  summary: string;
  difficulty: DifficultyLevel;
  mastery: number; // 0 to 100
  status: ConceptStatus;
  prerequisites: string[]; // IDs of prerequisite ConceptNodes in the same subject
  relatedConcepts: string[]; // IDs of related ConceptNodes in the same subject
  keywords?: string[];
  keyPoints?: string[];
  examples?: string[];
  sourcePages?: number[];
  sourceEvidence?: string[];
  revisionHistory?: RevisionHistoryEntry[];
  importance?: string;
  importanceScore?: number;
  extractionSource?: string;
  lastReviewedAt?: string;
  nextRevisionAt?: string;
  practiceCount: number;
}

export interface TutorMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  mode: TutorMode;
  conceptId?: string;
  createdAt: string;
}

export interface AssessmentQuestion {
  id: string;
  questionNumber?: number;
  conceptId: string;
  conceptName?: string | null;
  prompt: string;
  options: string[];
  correctIndex?: number | null;
  explanation?: string;
  selectedIndex?: number | null;
  status?: 'correct' | 'incorrect' | 'unanswered';
  difficulty?: string;
  sourceReference?: string | null;
  sourceEvidence?: string[];
  sourcePages?: number[];
}

export interface TopicPerformanceItem {
  topic: string;
  total: number;
  correct: number;
  incorrect: number;
  unanswered: number;
  accuracyPercent: number;
}

export interface AssessmentRecord {
  id: string;
  subjectId?: string;
  subjectName?: string;
  chapterOrTopic?: string;
  title: string;
  conceptIds: string[];
  questions: AssessmentQuestion[];
  totalQuestions?: number;
  correctCount?: number;
  incorrectCount?: number;
  unansweredCount?: number;
  scorePercent?: number;
  accuracyPercent?: number;
  performanceStatus?: string;
  timeTakenSeconds?: number | null;
  completedAt?: string;
  weakConceptIds: string[];
  misconceptionAnalysis?: string;
  recommendations?: string[];
  topicBreakdown?: TopicPerformanceItem[];
  createdAt: string;
}

export interface Subject {
  id: string;
  name: string;
  category: AcademicStream;
  level: string;
  description: string;
  pedagogyFocus: string;
  materials: StudyMaterial[];
  chapters: Chapter[];
  concepts: ConceptNode[];
  conversations: TutorMessage[];
  assessments: AssessmentRecord[];
  createdAt: string;
  updatedAt: string;
}

export interface ConceptGap {
  id: string;
  prerequisiteConcept: ConceptNode;
  blockedConcepts: ConceptNode[];
  gapType: 'prerequisite_gap' | 'revision_gap';
  severity: 'high' | 'medium' | 'low';
  reason: string;
}

export interface LearningPathStep {
  order: number;
  concept: ConceptNode;
  stepType: 'fix_gap' | 'revise' | 'learn_core' | 'advance';
  reason: string;
  prerequisiteNames: string[];
  isUnlocked: boolean;
}

export interface RevisionItem {
  concept: ConceptNode;
  dueLabel: string;
  urgency: 'overdue' | 'due_today' | 'upcoming';
  daysUntilDue: number;
}

export interface SubjectSummaryMetrics {
  subjectId: string;
  progressPercent: number;
  masteredCount: number;
  revisionCount: number;
  inProgressCount: number;
  notStartedCount: number;
  gapCount: number;
  latestAssessment?: AssessmentRecord;
  nextRecommendedActivity: {
    label: string;
    detail: string;
    actionType: 'tutor' | 'assessment' | 'upload';
    conceptId?: string;
  };
}

export type SubjectMetrics = SubjectSummaryMetrics;

export interface DetectedMaterialAnalysis {
  detectedSubject: string;
  isUncertainSubject?: boolean;
  suggestedCategory: string;
  suggestedLevel: string;
  pedagogyFocus: string;
  documentSummary: string;
  sourceFormat?: string;
  unitLabel?: 'page' | 'slide';
  chapters: Array<{
    title: string;
    topics: string[];
  }>;
  concepts: Array<{
    tempId: string;
    name: string;
    topic: string;
    chapterTitle: string;
    summary: string;
    difficulty: DifficultyLevel;
    keywords?: string[];
    keyPoints?: string[];
    examples?: string[];
    sourcePages?: number[];
    sourceEvidence?: string[];
    importanceScore?: number;
    importance?: string;
    prerequisiteTempIds: string[];
    relatedTempIds: string[];
  }>;
}

export interface MaterialExtractionMeta {
  fileName: string;
  mimeType: string;
  sourceFormat?: 'pdf' | 'pptx' | 'ppt' | 'image' | 'text' | string;
  unitLabel?: 'page' | 'slide';
  fileHash: string;
  pageCount: number;
  totalChars: number;
  isScanned: boolean;
  requiresOcr?: boolean;
  ocrAvailable?: boolean;
  libreOfficeAvailable?: boolean;
  warnings?: string[];
  extractionEngineStatus?: string;
  excerpt: string;
  extractedText: string;
  duplicateWarning?: {
    materialId: string;
    title: string;
    fileName: string;
    subjectId: string;
    subjectName: string;
  } | null;
}

export interface DashboardMetrics {
  studyStreakDays: number;
  learningMinutesTotal: number;
  todayActionsCount: number;
  todayMinutes: number;
  weeklyLearningChart: Array<{
    date: string;
    label: string;
    actions: number;
    minutes: number;
    quizzes: number;
    reviews: number;
  }>;
  recentActivity: Array<{
    id: string;
    type: 'assessment' | 'practice' | 'revision' | 'upload' | string;
    title: string;
    detail: string;
    subjectId?: string | null;
    timestamp: string;
  }>;
  revisionHistory: Array<{
    conceptId: string;
    conceptName: string;
    subjectId: string;
    subjectName: string;
    action: string;
    mastery: number;
    nextRevisionAt?: string | null;
    note?: string;
    timestamp: string;
  }>;
}

export interface ConceptExplainResponse {
  concept_id: number;
  concept_name: string;
  style: string;
  target_difficulty: string;
  summary: string;
  explanation: string;
  step_by_step_points: string[];
  example_or_analogy: string;
  key_takeaways: string[];
  source_pages: number[];
  grounded_evidence: string[];
  model_used: string;
  warnings: string[];
}

export interface SubscriptionPlan {
  code: 'free_trial' | 'student_basic' | 'student_pro';
  name: string;
  priceInr: number;
  currency: string;
  billingPeriod: string;
  trialDays: number;
  tagline: string;
  features: string[];
  popular: boolean;
}

export interface PlansCatalog {
  currency: string;
  trialDays: number;
  taxRatePercent: number;
  cancellationPolicy: 'period_end' | 'immediate';
  provider: string;
  razorpayMode: 'test' | 'live';
  livePaymentsEnabled: boolean;
  webhookConfigured?: boolean;
  sandboxMode: boolean;
  razorpayKeyId?: string | null;
  supportedMethods: string[];
  plans: SubscriptionPlan[];
}

export interface BillingTransaction {
  id: string;
  provider: string;
  orderId: string;
  paymentId: string;
  planCode: string;
  planName: string;
  receiptNumber?: string | null;
  signatureVerified: boolean;
  amountInr: number;
  taxInr: number;
  currency: string;
  status: string;
  method: string;
  failureReason?: string | null;
  eventType: string;
  billingName?: string | null;
  billingEmail?: string | null;
  billingAddress?: string | null;
  billingState?: string | null;
  billingPincode?: string | null;
  invoiceAvailable: boolean;
  createdAt: string;
}

export interface BillingProfile {
  name: string;
  email: string;
  address: string;
  state: string;
  pincode: string;
}

export interface SubscriptionStatus {
  studentId: string;
  isDemo: boolean;
  planCode: 'free_trial' | 'student_basic' | 'student_pro' | 'demo';
  planName: string;
  status: 'trialing' | 'active' | 'cancelled' | 'expired' | 'demo';
  hasAccess: boolean;
  isTrial: boolean;
  trialEligible: boolean;
  trialDaysRemaining: number;
  trialApproachingExpiry: boolean;
  trialStartedAt?: string | null;
  trialExpiresAt?: string | null;
  currentPeriodStart?: string | null;
  currentPeriodEnd?: string | null;
  renewalAmountInr: number;
  cancelAtPeriodEnd: boolean;
  cancelledAt?: string | null;
  cancellationPolicy: 'period_end' | 'immediate';
  policyExplanation: string;
  livePaymentsEnabled: boolean;
  razorpayMode: 'test' | 'live';
  sandboxMode: boolean;
  billingProfile?: BillingProfile;
  billingHistory: BillingTransaction[];
}

export interface CheckoutOrderPayload {
  provider: string;
  mode: string;
  isSandbox: boolean;
  keyId: string;
  orderId: string;
  baseAmountInr: number;
  taxRatePercent: number;
  taxAmountInr: number;
  amountPaise: number;
  amountInr: number;
  currency: string;
  planCode: 'student_basic' | 'student_pro';
  planName: string;
  billingPeriod: string;
  nextBillingDate: string;
  receipt: string;
  supportedMethods: string[];
  billingDetails: BillingProfile;
}

export interface OrderStatusResponse {
  orderId: string;
  planCode: string;
  planName: string;
  orderStatus: 'created' | 'paid' | 'failed' | 'cancelled';
  amountInr: number;
  failureReason?: string | null;
  verified: boolean;
  paymentId?: string | null;
  receiptNumber?: string | null;
  subscription: SubscriptionStatus;
}

export interface VoiceCapabilities {
  provider: string;
  configured: boolean;
  defaultLanguage: string;
  supportedLanguages: string[];
  voices: Record<string, string>;
  voiceCatalog: Record<string, string[]>;
  reason?: string | null;
  message: string;
}
