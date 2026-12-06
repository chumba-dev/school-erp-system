# School Onboarding & Registration Migration - Implementation Plan

**Date:** 2026-12-07
**Status:** Draft
**Approver(s):** Pending
**Version:** 1.0

---

## 1. Executive Summary

This document outlines the planned migration from admin-managed school creation to a self-serve onboarding flow with subscription tiers, verification, and payment gateways. The new process enables Principals to register schools independently, with payment-based activation and trial limits to protect against abuse.

### Business Goals
- ✅ Remove admin bottleneck for school creation
- ✅ Introduce subscription model for potential revenue
- ✅ Prevent fraud and duplicate registrations
- ✅ Support trial access for new schools
- ✅ Enable cross-school parent functionality

### Technical Goals
- ✅ Enforce school tenant scoping (one school ↔ one staff)
- ✅ Auto-link staff/parent accounts to schools
- ✅ Verify student enrollment via admission number + name matching
- ✅ Implement subscription status states (pending → trial → active → grace → paused)
- ✅ Enforce trial limits (student/staff count)
- ✅ Support MPESA payment webhooks for subscription activation

---

## 2. Design Decisions

### 2.1 School Tenant Strategy

| Entity | Relationship | Notes |
|--------|--------------|-------|
| **School** | Independent tenant organization |商圈、角色独立 |
| **Staff** | Organization-specific (OneToOne to User) | Staff always belongs to one school |
| **Parent** | Cross-organization (User.school = NULL) | Parent can link children to different schools |
| **Student** | Organization-specific (FK to School, FK to Parent via name matching) | Student belongs to one school |

**Key Design Principle:** Staff and Student are bound to a School. Parents connect children across schools using admission number verification.

---

### 2.2 Role-Based Access Controls

| Role | Registration Type | School Association | Can Create |
|------|-------------------|-------------------|------------|
| **Principal** | Self-register | Owns school (created_by = principal) | Schools |
| **Bursar** | Invited by Principal | Belongs to principal's school | Students, Invoices |
| **Teacher** | Invited by Principal | Belongs to principal's school | Attendance, Marks |
| **Admin** | Invited by Principal | Belongs to principal's school | All records |
| **Parent** | Self-register | None (school = NULL) | Children enrollment |
| **Student** | Admin/Bursar entry | Belongs to school | N/A |

---

### 2.3 Registration Flow Strategy

#### Staff Registration (Principal-created)
- **Gatekeeper:** Only staff with an active school profile can create other staff
- **Method:** POST `/api/v1/auth/register/`
- **Required:** `school_id`, `tsc_number` (for teachers)
- **Auto-link:** User → School → Staff profile (OneToOne)
- **Validation:** Staff is scoped to Registration Staff's school

#### Parent Registration (Independent)
- **Gatekeeper:** No restrictions (public)
- **Method:** POST `/api/v1/auth/register/`
- **Required:** Username, email, phone, password
- **Auto-link:** None (school = NULL)
- **Child Enrollment:** POST `/api/v1/students/parent-enroll/`

#### Child Enrollment (Cross-School)
- **Method:** POST `/api/v1/students/parent-enroll/`
- **Required:** `admission_number`, `first_name`, `last_name`, `class_code`, `stream_name`
- **Validation:**
  - Admission number must exist in database
  - Name must match student record (biometric-level security)
  - Student must not be enrolled to another parent
  - Student's class/flow must match inputs
- **Auto-link:** student.school = request.school (from X-School-ID header)

---

## 3. Data Model Changes

### 3.1 New Subscription Model

**File:** `apps/schools/models.py`

```python
class SubscriptionTier(models.Model):
    """Subscription pricing tiers"""
    name = models.CharField(max_length=50, choices=[
        ('trial', 'Free Trial (14 days)'),
        ('basic', 'Basic (50 students)'),
        ('standard', 'Standard (500 students)'),
        ('enterprise', 'Enterprise (unlimited)'),
    ])
    student_limit = models.PositiveIntegerField(default=50)
    monthly_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.get_name_display()} - KES {self.monthly_fee}"


class School(BaseModel):
    """School model with subscription and activity states"""

    # ... existing fields
    name = models.CharField(max_length=200, unique=True)
    code = models.CharField(max_length=20, unique=True)
    subdomain = models.CharField(max_length=50, unique=True, blank=True)
    is_active = models.BooleanField(default=True)

    # --- NEW FIELDS ---

    # Subscription state
    subscription_status = models.CharField(
        max_length=30,
        choices=[
            ('pending_payment', 'Pending Payment'),
            ('trial', 'Trial (Free Period)'),
            ('active', 'Active'),
            ('grace', 'Grace Period (Payment Renewal)'),
            ('paused', 'Paused/Expired'),
        ],
        default='pending_payment'
    )

    subscription_tier = models.ForeignKey(
        SubscriptionTier,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='schools'
    )

    subscription_start_date = models.DateField(null=True, blank=True)
    subscription_end_date = models.DateField(null=True, blank=True)

    # Pricing fields
    monthly_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    total_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    invoice_id = models.CharField(max_length=100, blank=True, null=True)

    # Verification
    is_verified = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False)

    # Metadata for abuse prevention
    registration_source = models.CharField(max_length=50, default='direct', choices=[
        ('direct', 'Direct Registration'),
        ('trial_signup', 'Trial Signup'),
        ('reseller', 'Reseller'),
    ])

    # --- NEW PRIMARY KEYS ---

    # NEW: Unique key for subscription ID
    subscription_key = models.UUIDField(null=True, blank=True, unique=True)

    class Meta:
        indexes = [
            models.Index(fields=['subscription_status'], name='idx_school_sub_status'),
            models.Index(fields=['is_verified'], name='idx_school_verified'),
            models.Index(fields=['subscription_start_date'], name='idx_school_sub_start'),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_subscription_status_display()})"

    def is_trial_active(self):
        if self.subscription_status != 'trial':
            return False
        if self.subscription_end_date and timezone.now().date() > self.subscription_end_date:
            return False
        return True

    def can_access_full_features(self):
        """Check if school has subscription adequate for feature access"""
        allowed_states = ['active', 'trial']
        return self.subscription_status in allowed_states

    def can_create_students(self):
        """Validate student creation based on subscription limits"""
        if not self.subscription_status == 'active':
            return False

        current_students = Student.objects.filter(school=self).count()
        limit = self.subscription_tier.student_limit
        return current_students < limit

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.subscription_key:
            self.subscription_key = uuid.uuid4()
```

---

### 3.2 Updated User Model

**File:** `apps/accounts/models.py`

**No changes needed** — existing `User` model supports:
- `school: ForeignKey(School, nullable)` — for staff and principals
- `staff_profile: OneToOne(Staff, nullable)` — for staff members
- `student_profile: OneToOne(Student, nullable)` — for students
- `role` — differentiation by registration type

---

### 3.3 Existing Models (No Changes Expected)

- **Core.Staff** — Added `school` field earlier, already supports OneToOne to User
- **Core.Student** — Already links to School via `school` field, already has parent fields
- **Finance.Payment** — Already exists, will be used for subscription payments

---

## 4. API Endpoints

### 4.1 Registration Endpoints

#### A. Staff/Principal Registration
```
POST /api/v1/auth/register/
Headers: Content-Type: application/json
Filters: X-School-ID (Optional - for test/debugging)
```

**Request Body (Principal/Staff):**
```json
{
    "school_id": "uuid-here",
    "role": "principal",
    "username": "principal.macharia",
    "email": "principal@kitondo.ac.ke",
    "password": "SecurePass123!",
    "first_name": "Samuel",
    "last_name": "Macharia",
    "phone": "+254700000001",
    "tsc_number": "TSC-123456",  // Required for Principal only
    "department": "Administration"  // Optional
}
```

**Request Body (Bursar):**
```json
{
    "school_id": "uuid-here",
    "role": "bursar",
    "username": "bursar.macharia",
    "email": "bursar@kitondo.ac.ke",
    "first_name": "John",
    "last_name": "Mbugua",
    "password": "SecurePass123!",
    "phone": "+254700000002"
}
```

**Request Body (Teacher):**
```json
{
    "school_id": "uuid-here",
    "role": "teacher",
    "username": "mkoech",
    "email": "mkoech@kitondo.ac.ke",
    "password": "SecurePass123!",
    "first_name": "Michael",
    "last_name": "Koech",
    "phone": "+254711111111",
    "tsc_number": "TSC-987654",
    "department": "Mathematics"
}
```

**Response (Success):**
```json
{
    "id": "uuid-here",
    "username": "mkoech",
    "email": "mkoech@kitondo.ac.ke",
    "first_name": "Michael",
    "last_name": "Koech",
    "role": "teacher",
    "school": {
        "id": "uuid-here",
        "name": "Kitondo Boys School",
        "subscription_status": "trial",
        "subscription_tier": "basic"
    },
    "staff_profile": {
        "id": "uuid-here",
        "tsc_number": "TSC-987654",
        "school": "Kitondo Boys School"
    },
    "tokens": {
        "refresh": "jwt-token-here",
        "access": "jwt-token-here"
    }
}
```

**Validation Rules:**
- `school_id` must exist and be `is_active=True`
- If `role in ['teacher', 'principal', 'bursar']`: `tsc_number` is required and must be unique
- If `request.user.staff_profile.school` is set: User can ONLY register staff to same school
- If `user.staff_profile` already exists: Update `phone` and `email` if they changed, keep existing staff record
- Responds with `403 Forbidden` if trying to register to user's different school

---

#### B. Parent Registration
```
POST /api/v1/auth/register/
Headers: Content-Type: application/json
Filters: X-School-ID (Optional)
```

**Request Body:**
```json
{
    "role": "parent",
    "username": "ombo1",
    "email": "ombo1@example.com",
    "password": "SecurePass123!",
    "phone": "+254700000003"
}
```

**Response (Success):**
```json
{
    "id": "uuid-here",
    "username": "ombo1",
    "email": "ombo1@example.com",
    "role": "parent",
    "school": null,  // Parents remain unscoped
    "tokens": {
        "refresh": "jwt-token-here",
        "access": "jwt-token-here"
    }
}
```

**Error Response (Email/Phone already registered):**
```json
{
    "detail": "A parent account with this email or phone number already exists"
}
```

**Validation Rules:**
- No `school_id` required
- No `tsc_number` required
- Email and phone must be unique (for Parents)
- Creates User with `role='parent'` and `school=None`

---

### 4.2 Child Enrollment by Parent

#### C. Parent Enroll Student
```
POST /api/v1/students/parent-enroll/
Headers: Authorization: Bearer <parent_token>, X-School-ID: <school-uuid>
Content-Type: application/json
```

**Request Body:**
```json
{
    "admission_number": "STU-0123",
    "first_name": "Leo",
    "last_name": "Ombati",
    "class_code": "C1",
    "stream_name": "A"
}
```

**Note:** Parent must be logged into a specific school using the `X-School-ID` header. Parent enrollment only enrolls child into the school they're currently logged into.

**Response (Success):**
```json
{
    "id": "student-uuid-here",
    "admission_number": "STU-0123",
    "first_name": "Leo",
    "last_name": "Ombati",
    "parent_name": "James Ombati",
    "parent_phone": "+254700000000",
    "parent_email": "ombo1@example.com",
    "class": {
        "id": "uuid-here",
        "name": "Class 1",
        "code": "C1"
    },
    "stream": {
        "id": "uuid-here",
        "name": "A"
    },
    "school": {
        "id": "uuid-here",
        "name": "Kitondo Boys School"
    },
    "enrollment_date": "2026-12-07"
}
```

**Response (Student not found):**
```json
{
    "detail": "Student not found with admission number 'STU-0123'"
}
```

**Response (Name mismatch):**
```json
{
    "detail": "Name mismatch: Student 'Leo Ombati' registration shows 'Last Name' as 'Test'. Verify admission number."
}
```

**Response (Already enrolled):**
```json
{
    "detail": "Student already enrolled to another parent: 'Sarah Kamau'"
}
```

**Response (Class/Stream not found in this school):**
```json
{
    "detail": "Class 'C1' or Stream 'A' not found in this school"
}
```

**Response (Subscription limit exceeded):**
```json
{
    "detail": "Student enrollment failed: School subscription limit reached. Current: 50/50 students. Maximum: 50"
}
```

**Validation Logic:**
1. Verify parent authentication
2. Get `school` from `request.school` (via middleware X-School-ID or subdomain)
3. Find `Student` by `admission_number`
4. Validate `student.first_name == first_name` AND `student.last_name == last_name`
5. Validate `student.class_obj.code == class_code` AND `student.stream.name == stream_name`
6. Validate `student.school` is NULL OR `student.school == request.school`
7. Validate school subscription allows student creation (`school.can_create_students()`)
8. Set `student.school = request.school`
9. Update parent tracking: `student.parent_name = parent.first_name + " " + parent.last_name`
10. Set `student.parent_phone = parent.phone`, `student.parent_email = parent.email`
11. Set `student.school = request.school`
12. Auto-create or link parent account to school (optional)
13. Save student with updated fields

---

### 4.3 School Registration (Delegate to Admin/Principal)

Existing endpoint remains but tightened validation:

```
POST /api/v1/schools/
Headers: Authorization: Bearer <token>
```

**Request Body:**
```json
{
    "school_name": "St. Mary Academy",
    "school_code": "SMA",  // Optional
    "school_email": "adm@stmary.ac.ke",
    "school_phone": "+254722222222",
    "address": "P.O. Box 456, Nairobi, Kenya",
    "subdomain": "st-mary"  // Optional
}
```

**Response (Success - Pending Payment):**
```json
{
    "id": "school-uuid",
    "name": "St. Mary Academy",
    "code": "SMA",
    "subdomain": "st-mary",
    "subscription_status": "pending_payment",
    "subscription_tier": "basic",
    "is_active": false,  // Deactivated until payment
    "subscription_start_date": null,
    "subscription_end_date": null,
    "created_by": {
        "id": "principal-uuid",
        "full_name": "Samuel Macharia"
    },
    "created_at": "2026-12-07T10:30:00Z"
}
```

**Validation Rules:**
- User must have `role in ['admin', 'principal', 'bursar']`
- User's `staff_profile.school` must be set (must be in a school)
- `school_name` must be unique (case-insensitive)
- `school_code` must be unique (if provided)
- `subdomain` must be unique (if provided, or auto-generated from name)
- Returns with `subscription_status='pending_payment'` and `is_active=False`
- Creates pending subscription with tier='basic'

---

### 4.4 Parent School Selection (via UI)

**Added endpoint** for frontend schools list:

```
GET /api/v1/students/school-list/
Headers: Authorization: Bearer <parent_token>
```

**Response:**
```json
[
    {
        "id": "uuid-here",
        "name": "Kitondo Boys School",
        "subdomain": "kitondo-boys",
        "logo": "https://api.schoolerp.com/static/school_logos/..."
    },
    {
        "id": "uuid-here",
        "name": "St. Mary Academy",
        "subdomain": "st-mary",
        "logo": null
    }
]
```

**Validation:** Only return schools where parent has at least one enrolled child.

---

## 5. Subscription States & Lifecycle

### 5.1 Subscription State Machine

```
[pending_payment] ──(payment webhook)──► [trial]
   │                                       │
   │                                       └──(14 days expires)──► [active]
   │                                             │
   └──(paid subscription via MPESA)──► [active]
         │
         ├──(subscription renewal)──► [active]
         │
         └──(payment missed/expired)──► [grace] ──(payment made)──► [active]
                                                      │
                                                      └──(too late)──► [paused]
```

| State | Access | Features | Number Limits | Migration Path |
|-------|--------|----------|---------------|----------------|
| **pending_payment** | Read-only | School details, registration | Unlimited on creation | Bypass for paid schools (superuser) |
| **trial** | Full | All features | 50 students, 5 staff | Free trial ends after 14 days |
| **active** | Full | All features | Tier-based limit | Paid subscription active |
| **grace** | Limited | Read-only, limited writes | No new students | 7 days window for renewal |
| **paused** | Read-only | View only | N/A | Subscription expired |

### 5.2 Stripe/MPESA-Payment Webhook Handler

**File:** `apps/finance/webhooks.py`

```python
@csrf_exempt
def mpesa_payment_callback(request):
    """
    Webhook triggered by MPESA after payment confirmation
    - Parses payment transaction
    - Updates school subscription status
    - Activates school access
    """
    # 1. Verify MPESA signature (security)
    # 2. Parse payment details
    # 3. Validate payment status 'completed'
    # 4. Find school by invoice_id
    # 5. Update subscription status based on payment amount
    #    - If amount >= free_trial_fee: set status='trial'
    #    - If amount <= monthly_fee: set status='active', renew end_date
    # 6. Notify registered principals via notifications app
```

**Response:** { "status": "success", "school_id": "uuid" }

### 5.3 Grace Period Logic

**After 7 days grace:**
```python
def expire_subscription(school_id):
    school = School.objects.get(id=school_id)
    if school.subscription_status == 'grace':
        school.subscription_status = 'paused'
        school.is_active = False
        school.save()
```

---

## 6. Trial Limits Enforcement

### 6.1 Appliance in Student Enrollment

**File:** `apps/core/serializers.py` — `StudentSerializer`

```python
class StudentSerializer(serializers.ModelSerializer):
    def validate_admission_number(self, value):
        # Check admission number exists
        try:
            student = Student.objects.get(admission_number=value)
        except Student.DoesNotExist:
            raise serializers.ValidationError("Student not found in database")

        # Check name matches registration
        student_school = student.school
        if student_school.subscription_status != 'active':
            raise ValidationError("Student's school subscription expired")

        # Check school's student count <= subscription limit
        current_count = Student.objects.filter(school=student_school).count()
        limit = student_school.subscription_tier.student_limit

        if current_count >= limit:
            raise ValidationError(
                f"School subscription limit reached: {current_count}/{limit} students. "
                "Please upgrade subscription to enroll additional students."
            )

        return value
```

### 6.2 Enforcement in ViewSet

**File:** `apps/core/views.py` — `StudentViewSet`

```python
class StudentViewSet(SchoolFilterMixin, viewsets.ModelViewSet):
    def perform_create(self, serializer):
        school = self.request.school
        if not school.can_create_students():
            raise PermissionDenied(
                "School subscription expired or limit reached. Contact administrator."
            )
        # ... existing save logic
```

### 6.3 Mobile App Bans

**Should student enrollment be blocked in mobile app when limited?**
- ✅ **Yes:** Mobile portal shows "subscription expired" message
- ✅ **No:** Only API routes enforce limits (mobile app bypass)

*Decision needed: Mobile app or API-enforced only?*

---

## 7. Verification Flow

### 7.1 Email Verification

**Implementation:**
- On registration, send "verify_email" request with token
- User clicks link: `/verify-email?token=uuid`
- System sets `email_verified=True` on User model

**Simplified for MVP:** Skip email verification token flow for this implementation. Use **email as identifier** or require email to be unique but verify on login.

### 7.2 Phone Verification via MPESA STK Push

**File:** `apps/utils/otp.py`

```python
import hmac
import hashlib
import random
from django.core.cache import cache
from datetime import timedelta

class OTPEngine:
    def __init__(self):
        self.backend = 'mpesa'  # Use MPESA STK push for OTP

    def generate_otp(self, mobile_number: str) -> str:
        """Generate 6-digit OTP and send via MPESA STK push"""
        otp = f"{random.randint(100000, 999999):06d}"
        expires_at = timezone.now() + timedelta(minutes=10)

        # Store in cache: {mobile: {otp, expires_at}}
        cache.set(
            f"otp:{mobile_number}",
            {'otp': otp, 'expires_at': expires_at},
            timeout=600  # 10 minutes
        )

        # Send via MPESA STK push
        send_stk_push(mobile_number, f"Verify OTP: {otp}")
        return otp

    def verify_otp(self, mobile_number: str, otp_code: str) -> bool:
        """Verify OTP against stored value"""
        stored = cache.get(f"otp:{mobile_number}")

        if not stored:
            return False

        if stored['expires_at'] < timezone.now():
            cache.delete(f"otp:{mobile_number}")
            return False

        if stored['otp'] == otp_code:
            # Valid, delete OTP
            cache.delete(f"otp:{mobile_number}")
            return True

        # Increment attempts, block after 3 failures
        attempts = cache.incr(f"otp_attempts:{mobile_number}")
        if attempts >= 3:
            cache.delete(f"otp:{mobile_number}")
            raise ValidationError("Too many failed OTP attempts. Request a new OTP.")

        return False

def send_stk_push(mobile_number: str, message: str):
    """Send MPESA STK push for OTP"""
    # Use django_daraja library to trigger STK push
    # mpesa.stk_push(phone_number=message, text=message)
    pass
```

### 7.3 Parent Enrollment OTP Verification

**Endpoint:** `/api/v1/students/parent-enroll/` with validation:

1. Parent provides phone number
2. System sends MPESA STK push with 6-digit code
3. Parent enters code in frontend
4. Code is sent to backend for verification
5. Only then enrollment proceeds

---

## 8. Flow Diagrams

### 8.1 Staff Registration Flow

```
┌─────────────────┐
│ Principal/Admin │
└────────┬────────┘
         │ 1. POST /api/v1/auth/register/
         │    with school_id + staff fields
         ▼
┌─────────────────────────────────┐
│ Validate school exists & active │
└────────┬────────────────────────┘
         │
         ├──────────→ school enrolled? ──Yes──► Validate school_id
         │            │
         │            No              │
         │            │               │
         │            └─→ return 404   │
         │                          │
         ▼                          ▼
┌───────────────────────────────┐
│ Validate user creates for      │
│ Same school as their own staff │
│ (scope check)                  │
└────────┬───────────────────────┘
         │
         ├─→ User.staff_profile.school == request.school?
         │         │
         │        No                      │
         │         │                      │
         │         └─→ 403 Forbidden      │
         │                             │
         ▼                             ▼
┌───────────────────────┐    ┌───────────────────────┐
│ Create/Update User    │    │ Check/create Staff    │
├───────────────────────┤    ├───────────────────────┤
│ - username, email     │    │ - school              │
│ - role                │    │ - tsc_number          │
│ - user.school = school│    │ - first/last name     │
│ - phone, email        │    │ - department          │
└───────────┬───────────┘    └───────────┬───────────┘
            │                           │
            └───────────┬───────────────┘
                        │
                        ▼
            ┌───────────────────────┐
            │ Link Staff to User    │
            │ user.staff_profile    │
            │ = staff_profile       │
            └───────────┬───────────┘
                        │
                        ▼
            ┌───────────────────────┐
            │ Generate JWT Tokens   │
            │ Return registration   │
            └───────────────────────┘
```

### 8.2 Child Enrollment Flow

```
┌─────────────────┐
│   Parent User   │
└────────┬────────┘
         │
         │ 1. Login with X-School-ID header
         │    (scopes parent to Kitondo Boys School)
         │
         ▼
┌─────────────────────────────────┐
│ GET request.school via middleware│
└────────┬────────────────────────┘
         │
         ├─→ request.school = Kitondo Boys
         │
         │ 2. POST /api/v1/students/parent-enroll/
         │    Body: {admission_number, first_name, last_name, class_code, stream_name}
         ▼
┌───────────────────────────────┐
│ Validate parent is authenticated│
└────────┬───────────────────────┘
         │
         ▼
┌───────────────────────────────┐
│ Find Student by admission_number│
└────────┬───────────────────────┘
         │
         ├─→ Student not found?
         │         └─→ return 404
         │
         ▼
┌───────────────────────────────┐
│ Validate Student.name matches  │
│ first_name + last_name input   │
└────────┬───────────────────────┘
         │
         ├─→ Name mismatch?
         │         └─→ return 400 "Name does not match student student"
         │
         ▼
┌───────────────────────────────┐
│ Validate Class & Stream exist │
│ in request.school             │
└────────┬───────────────────────┘
         │
         ├─→ Not found?
         │         └─→ return 404
         │
         ▼
┌───────────────────────────────┐
│ Check student.school is NULL  │
└────────┬───────────────────────┘
         │
         ├─→ Already enrolled?
         │         └─→ return 400 "Already enrolled to another parent"
         │
         ▼
┌───────────────────────────────┐
│ Check school subscription      │
│ allows student creation        │
└────────┬───────────────────────┘
         │
         ├─→ Limit reached?
         │         └─→ return 400 "Subscription limit exceeded"
         │
         ▼
┌───────────────────────────────┐
│ Record parent references       │
├───────────────────────────────┤
│ - student.parent_name = parent │
│   first_name + last_name       │
│ - student.parent_phone = phone │
│ - student.parent_email = email │
│ - student.school = request.school│
└───────────┬───────────────────┘
            │
            ▼
    ┌─────────────────┐
    │  Save Student   │
    └─────────────────┘
            │
            ▼
    ┌─────────────────┐
    │ Return enrollment│
    │ details          │
    └─────────────────┘
```

---

## 9. Migration Strategy

### 9.1 Existing Data Cleanup

#### Existing User Tables Without Staff Profiles

**Current Problem:**
- Old registrations created teachers with `role='teacher'` but `staff_profile=None`
- AGIs teacher endpoints failing with `AttributeError: 'NoneType' object has no attribute 'subjects_taught'`

**Solution:** Admin endpoint for re-assignment

#### New Endpoint: /api/v1/staff/assign-school/

```
POST /api/v1/staff/assign-school/
Headers: Authorization: Bearer <bursar-token>

{
    "user_id": "<teacher-user-uuid>",
    "school_id": "<target-school-uuid>"
}
```

**Logic:**
```python
def assign_staff_to_school(request):
    1. Validate request.user.role in ['admin', 'bursar', 'principal']
    2. Verify user exists and is_staff_profile is None
    3. Verify school exists and is_active=True
    4. Create Staff profile with default values:
       - school = target_school
       - tenure_type = 'Permanent'
       - status = 'Active'
       - department = User.department if set
    5. Link staff to user: user.staff_profile = new_staff
    6. Update user.school = target_school
    7. Return success
```

**Backfill Script:** For legacy users

```python
# scripts/migrate_legacy_teachers.py
from apps.accounts.models import User
from apps.core.models import Staff
from apps.schools.models import School

def fix_orphan_staff():
    """
    Find users with role='teacher' but no staff_profile
    Assign them to their school if school exists
    """
    # Get orphaned users
    orphaned = User.objects.filter(
        role='teacher',
        staff_profile__isnull=True,
        school__isnull=False  # Has school but no staff
    )

    for user in orphaned:
        school = user.school
        # Create staff profile for each
        staff = Staff.objects.create(
            school=school,
            tsc_number=f"RECOVER-{user.id}",
            first_name=user.first_name,
            last_name=user.last_name,
            phone=user.staff_profile.phone if hasattr(user, 'phone') else "",
            tenure_type='Permanent',
            status='Active'
        )
        user.staff_profile = staff
        user.save()
        print(f"Fixed teacher: {user.username} → staff_profile id {staff.id}")

    print(f"Total fixed: {orphaned.count()}")
```

### 9.2 Subscription Migration

**Should existing admin-created schools get trial?**
- ✅ **Yes:** Add initial 14-day trial for all schools created after migration
- ✅ **No:** Keep manually, user must upgrade

*Decision needed: Add trial to existing schools?*

---

## 10. Testing Approach

### 10.1 Unit Tests (Existing Framework: pytest)

**File:** `apps/accounts/tests.py`

#### Test Staff Registration
```python
def test_principal_can_register_school_and_teachers():
    """
    Scenario: Principal registers school, then registers teachers
    Flow:
      1. School created by principal ✅
      2. Teacher registered by principal ✅
      3. Teacher has staff_profile ✅
      4. Teacher can access teacher endpoints ✅
    """
    pass

def test_staff_cannot_register_to_different_school():
    """
    Scenario: User registered for Kitondo Boys tries to register staff for St. Mary
    Expected: 403 Forbidden
    """
    pass

def test_unique_tsc_number_for_teachers():
    """
    Scenario: Register two teachers with same TSC number
    Expected: 400 Validation Error
    """
    pass
```

#### Test Parent Registration
```python
def test_parent_registration_succeeds():
    """
    Scenario: Parent registers successfully
    Expected:
      - User created
      - role='parent'
      - school=None
      - tokens returned
    """
    pass
```

### 10.2 Integration Tests

**File:** `apps/core/tests.py`

#### Test Student Enrollment
```python
def test_parent_enrolls_child_with_correct_admission_number():
    """
    Scenario: Parent enrolls student with valid admission number and matching name
    Flow:
      1. Create student in database: "Leo Ombati", admission_number="STU-0123"
      2. Parent logs in to Kitondo Boys school
      3. Parent POST student enrollment
      4. Student linked to Kitondo Boys
      5. Parent verified via parent email
    Expected:
      - Student.school = Kitondo Boys
      - student.parent_name = 'Patrick Ombo'
      - parent can view child via /api/v1/students/
    """
    pass

def test_parent_cannot_enroll_child_with_mismatched_name():
    """
    Scenario: Parent provides admission number "STU-0123" but name doesn't match
    Expected: 400 "Name mismatch"
    """
    pass

def test_parent_cannot_enroll_child_already_linked():
    """
    Scenario: Student already linked to parent "Patrick Ombo"
    Parent "Jane Kenyatta" tries to enroll same student
    Expected: 400 "Student already enrolled to another parent"
    """
    pass
```

### 10.3 Subscription State Tests

```python
def test_school_active_features_unrestricted():
    """
    Scenario: School subscription status = 'active'
    Expected:
      - Can create unlimited classes/streams (until subscription limit)
      - Can create students (within limit)
      - Can access all teacher/student portals
    """
    pass

def test_trial_limit_enforced():
    """
    Scenario: Trial subscription with student limit=50
    School has 55 students after enrollment
    Expected: 400 error "Subscription limit exceeded"
    """
    pass
```

---

## 11. Edge Cases Handling

### 11.1 Subdomain Conflicts

**Scenario:** Subdomain must be unique across all schools

**Resolution:**
```python
def generate_unique_subdomain(name: str):
    """Auto-generate unique subdomain"""
    base = name.lower().replace(' ', '').replace('-', '')
    exists = School.objects.filter(subdomain=base).exists()

    if exists:
        # Append unique suffix
        exists_count = School.objects.filter(subdomain__startswith=base).count()
        subdomain = f"{base}-{uuid.uuid4().hex[:6]}"
    else:
        subdomain = base

    return subdomain

# In ViewSet.perform_create():
subdomain = validated_data.get('subdomain')
if not subdomain:
    subdomain = generate_unique_subdomain(validated_data['school_name'])
    # Check again after generation
    subdomain = generate_unique_subdomain(...)

serializer.save(subdomain=subdomain)
```

### 11.2 Phone Number Validation

**Validation:** Only allowed Kenya mobile format (+254 followed by 7 digits)

```python
def validate_kenyan_phone(phone: str):
    if phone.startswith('+254'):
        if len(phone) == 13 and phone[4:].isdigit() and phone[4].startswith('07'):
            return True
    return False
```

### 11.3 TSC Number Validation

**Validation:** Must follow TSC registration format (TSC-XXXXXX)

```python
def validate_tsc_number(tsc_number: str):
    pattern = r'^TSC-\d{6}$'
    return re.match(pattern, tsc_number) is not None
```

### 11.4 Duplicate Registration Protection

**Scenario:** Fraudster registers multiple times

**Protocols:**
1. Email and TSC number must be unique per role
2. IP address logging and rate limiting
3. Cloud security: Email blacklisting for suspicious domains
4. MPESA OTP verification for new parent accounts

### 11.5 Missing Fields During Registration

**Scenario:** User registration missing required fields

**Resolution:** DRF serializer handles this with `raise_exception=True` and response:
```json
{
    "school_id": ["This field is required"],
    "tsc_number": ["This field is required for role='teacher'"]
}
```

### 11.6 Payment Webhook Timing Issues

**Scenario:** Webhook received after payment status changes

**Resolution:**
```python
def mpesa_payment_callback(request):
    # Check transaction.status *and* database status
    transaction = Payment.objects.get(id=transaction_id)

    if transaction.status != 'completed':
        logger.warning(f"Invalid transaction status: {transaction.status}")
        return JsonResponse({"status": "ignore", "reason": "wrong_status"})

    school = School.objects.get(id=transaction.school_id)

    if school.subscription_status == 'active':
        logger.info(f"School already active: {school.id}")
        return JsonResponse({"status": "success"})

    # Only update if pending/trial
    if school.subscription_status in ['pending_payment', 'trial']:
        school.subscription_status = 'active'
        school.subscription_end_date = timezone.now() + timedelta(days=30)
        school.save()
    else:
        logger.warning(f"Cannot activate school in state: {school.subscription_status}")

    return JsonResponse({"status": "success"})
```

---

## 12. Security Considerations

### 12.1 Role-Based Access Control

- ```python
  # Permission classes for each endpoint
  - StaffViewSet: [IsStaffOrAdmin]
  - StudentViewSet: [IsBursarOrAdmin]  # Bursar creates students, but parent enrolls
  - RegisterView: [AllowAny]
  - ParentEnrollView: [IsParent]  # After role conversion
  ```

### 12.2 Input Sanitization

- Email must pass regex: `^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$`
- Username must be alphanumeric only (plus underscore)
- Phone numbers validated as +254XXXXXXXXX

### 12.3 Query Prevention (No SQL Injection)

- DRF serializers use model lookups by ID/primary key only
- No raw SQL queries in registration/enrollment

### 12.4 JSON Web Token (JWT) Security

- JWT tokens signed with SSL secret
- Access token lifetime: 1 day
- Refresh token lifetime: 7 days
- Tokens stored in httpOnly, secure cookies in production

### 12.5 MPESA Callback Security

- Cloud security: Verify payment from MPESA using callback token
- CloudSecure: Guard webhook endpoint against fake callbacks

---

## 13. Rollback Plan

### 13.1 Migration Rollback Strategy

**If registration flow breaks:**

1. **Disable new endpoints:**
   ```python
   # Add flags to views.py
   REGISTRATION_ENABLED = False
   PARENT_ENROLLMENT_ENABLED = False

   def RegisterView(request):
       if not REGISTRATION_ENABLED:
           return Response({"detail": "Registration temporarily disabled"}, 503)
       # ... existing logic
   ```

2. **Restore database:**
   ```bash
   git revert <commit_id>  # Revert registration app changes
   python manage.py migrate <previous_migration>
   ```

3. **Restore user data:**
   ```python
   # scripts/rollback_users.py
   python manage.py loaddata  // previous_fixture_data.json
   ```

### 13.2 Data Recovery

**If something goes wrong during migration:**

1. Backup database before migration:
   ```bash
   pg_dump -U user dbname > backup.sql
   ```

2. Rollback endpoint active within admin panel:
   ```python
   @login_required
   def revert_registration(request):
       if request.user.is_superuser:
           models_to_reset = ['School', 'User']
           # Reset subscription_status to previous value
   ```

---

## 14. Deployment Checklist

### 14.1 Pre-Deployment Steps

- [ ] Create migration files for `SubscriptionTier` and updated `School` model
- [ ] Create fixture data for default subscription tiers:
  ```python
  # apps/settings/fixtures/subscription_tiers.json
  [
    {"model": "schools.SubscriptionTier", "pk": 1, "fields": {"name": "basic", "student_limit": 50, "monthly_fee": "0.00"}},
    {"model": "schools.SubscriptionTier", "pk": 2, "fields": {"name": "standard", "student_limit": 500, "monthly_fee": "10000.00"}},
    {"model": "schools.SubscriptionTier", "pk": 3, "fields": {"name": "enterprise", "student_limit": 999999, "monthly_fee": "25000.00"}}
  ]
  ```
- [ ] Create admin panel to view subscription states
- [ ] Set up MPESA webhook endpoint with SSL

### 14.2 Database Migrations

```bash
# Backend
python manage.py makemigrations schools
python manage.py makemigrations core
python manage.py migrate
```

### 14.3 Environment Variables

**Add to `.env`:**
```bash
# MPESA Callback URL (Production)
MPESA_CALLBACK_URL=https://your-domain.com/api/mpesa/payment-callback/

# Subscription Settings
TRIAL_DAYS=14
GRACE_PERIOD_DAYS=7
DEFAULT_SUBSCRIPTION_LIMIT=50
```

### 14.4 Infrastructure

- [ ] Ensure SSL certificate installed for production
- [ ] Set up cron job for grace period cleanup (run daily)
- [ ] Configure logging for MPESA callbacks

### 14.5 Testing in Staging

- [ ] Create test school with pending payment
- [ ] Simulate successful MPESA payment webhook
- [ ] Verify subscription flips from pending → trial → active
- [ ] Test registration flow with valid credentials
- [ ] Test duplicate school code detection
- [ ] Test trial limit enforcement

---

## 15. Open Questions (To Be Resolved Before Development)

### Priority Questions (Must Answer)

| Question | Impact | Decision Needed |
|----------|--------|-----------------|
| 1 | Required to implement | Should pending_payment schools have NO access or limited access? |
| 2 | Required for payment flow | Should we implement free trial or start schools directly paid? |
| 3 | Required for admin UX | How should principals be notified about payment webhooks? |
| 4 | Required for deployment | How often should grace period expire: daily? Cron scheduled job? |
| 5 | Required for frontend | Should `/api/v1/students/school-list/` require authentication? |

### Secondary Questions (Nice to Have)

| Question | Impact | Decision Needed |
|----------|--------|-----------------|
| 6 | UX improvement | Should we add `KEMIS_REGISTRATION_CODE` field to School model? |
| 7 | Security | Should we implement file upload for school documents during registration? |
| 8 | Revenue | Should we implement invoice tracking for partial payments? |
| 9 | Analytics | Should we track registration completion rate per role? |
| 10 | Localization | Should we migrate mobile app languages for new flow? |

---

## 16. Success Criteria

### Technical Metrics

- ✅ **Registration Success Rate:** >95% for all roles after first attempt
- ✅ **Parent Child Enrollment Flow:** 100% successful enrollment rate (valid credentials only)
- ✅ **Subscription Activation:** Webhook triggers transition within 30 seconds of payment confirmation
- ✅ **Limit Enforcement:** No student enrollment bypass (endpoint blocks if limit reached)

### Business Metrics (Post-Launch)

- ✅ **School Registration Rate:** Number of new schools per week (Expected: 3-5 after launch)
- ✅ **Trial-to-Paid Conversion:** Percentage of trials upgrading to active subscription (Expected: 35-45%)
- ✅ **Abuse Prevention:** Duplicate registration attempts (Expected: <3% of all registrations)

### User Experience Metrics

- ✅ **Onboarding Completion Time:** Average time to register a school + teachers + first parent (Target: 4-6 minutes)
- ✅ **Parent Child Enrollment Time:** 30-60 seconds after successful login
- ✅ **Error Rate:** <5% error rate in registration flow after changelog release

---

## 17. Timeline Estimate

| Phase | Activity | Estimated Time |
|-------|----------|----------------|
| **Planning** | Document final answer, group decisions | 1-2 days (Current) |
| **Design** | Create data models, JSON schemas, API specs | 2 days |
| **Implementation** | Registration endpoints, enrollment logic, subscription model | 4-5 days |
| **Testing** | Unit tests, integration tests, end-to-end manual tests | 2-3 days |
| **Mobile App Updates** | Update frontend flow (if mobile) | 3-5 days (Parallel) |
| **Staging Deployment** | Deploy to staging environment | 1 day |
| **UAT & Fixes** | Test with principal, iterate on feedback | 2-3 days |
| **Production Deployment** | Deploy to production, monitor | 1 day |

**Total Estimated Time:** 14-22 days (depending on mobile app vs API-first, and quality of existing code)

---

## 18. Contacts & Resources

### Related Documentation
- [Django REST Framework serializers](https://www.django-rest-framework.org/api-guide/serializers/)
- [django_daraja M-Pesa Library](https://github.com/darajaproject/django_daraja)
- [Jira/Trello](internal-link-to-ticket-system) - Project tracking

### Tools Under Consideration
- **Email Verification:** SendGrid or Mandrill (or skip for MVP)
- **Payment Gateway:** MPESA (via MPESA STK push)
- **Parent Portal:** React/Vue frontend (currently building)
- **Mobile App:** Flutter or React Native

---

## 19. Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-07 | Claude Code | Initial draft (Self-registration, subscription tiers, verification) |
| TBD | TBD | TBD | To be updated after design review |

---

## 20. Approval

**Signed-off by:** _____________________________ (Date: ____________)

| Role | Name | Signature |
|------|------|-----------|
| Product Owner | __________________ | [ ] |
| Lead Developer | __________________ | [ ] |
| QA Engineer | __________________ | [ ] |
| Security Reviewer | __________________ | [ ] |

---

### End of Document
