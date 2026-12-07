from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.academics.models import AcademicYear, Class, Stream, Term
from apps.budget.models import BudgetCategory, BudgetLineItem, BudgetPeriod
from apps.core.models import Staff, Student
from apps.finance.models import Expense, ExpenseCategory, FeeInvoice, Payment
from apps.payroll.models import PayrollEntry, PayrollRun, SalaryStructure
from apps.schools.models import School


User = get_user_model()
REPORT_PATHS = [
    '/api/v1/reports/fee-collection/',
    '/api/v1/reports/outstanding-balances/',
    '/api/v1/reports/invoices/',
    '/api/v1/reports/expenses/',
    '/api/v1/reports/revenue-expenditure/',
    '/api/v1/reports/payroll/monthly/',
    '/api/v1/reports/payroll/department/',
    '/api/v1/reports/payroll/statutory/',
    '/api/v1/reports/budget/summary/',
    '/api/v1/reports/student/balances/',
    '/api/v1/reports/student/arrears/',
]


class ReportSchoolIsolationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.school = School.objects.create(
            name='Reporting Test School', code='RPT-001', subdomain='rpt-test',
            phone='0700000000', email='reporting@example.com',
        )
        self.other_school = School.objects.create(
            name='Other Reporting School', code='RPT-002', subdomain='rpt-other',
            phone='0700000001', email='other-reporting@example.com',
        )
        self.bursar = User.objects.create_user(
            username='reporting-bursar', password='private-test-password',
            role='bursar', school=self.school,
        )
        self.client.force_authenticate(self.bursar)
        self.staff = self._staff(self.school, 'RPT-STAFF-001')
        self.other_staff = self._staff(self.other_school, 'RPT-STAFF-002')
        self.academic_year = AcademicYear.objects.create(
            school=self.school, year=2026, start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        self.other_academic_year = AcademicYear.objects.create(
            school=self.other_school, year=2027, start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
        )
        self.term = Term.objects.create(
            school=self.school, academic_year=self.academic_year, term_number=1,
            name='Term 1', start_date=date(2026, 1, 1), end_date=date(2026, 4, 1),
        )
        self.other_term = Term.objects.create(
            school=self.other_school, academic_year=self.other_academic_year, term_number=1,
            name='Term 1', start_date=date(2027, 1, 1), end_date=date(2027, 4, 1),
        )
        self.student = self._student(self.school, 'RPT-STU-001', self.staff, self.academic_year, self.term)
        self.other_student = self._student(self.other_school, 'RPT-STU-002', self.other_staff, self.other_academic_year, self.other_term)
        self._create_finance(self.school, self.staff, self.student, self.academic_year, self.term, '100.00', '30.00', '10.00', 'RPT-A')
        self._create_finance(self.other_school, self.other_staff, self.other_student, self.other_academic_year, self.other_term, '900.00', '700.00', '500.00', 'RPT-B')
        self._create_payroll(self.school, self.staff, self.academic_year, '1000.00', 'RPT-A')
        self._create_payroll(self.other_school, self.other_staff, self.other_academic_year, '9000.00', 'RPT-B')
        self.budget_period = self._create_budget(self.school, self.academic_year, self.term, '100.00', 'RPT-A')
        self.foreign_budget_period = self._create_budget(self.other_school, self.other_academic_year, self.other_term, '900.00', 'RPT-B')

    @staticmethod
    def _staff(school, tsc_number):
        return Staff.objects.create(
            school=school, tsc_number=tsc_number, first_name='Test', last_name='Staff',
            tenure_type='Permanent', phone='0711111111',
        )

    @staticmethod
    def _student(school, admission_number, staff, academic_year, term):
        suffix = '1' if school.code == 'RPT-001' else '2'
        class_obj = Class.objects.create(school=school, code=f'C{suffix}', name=f'Class {suffix}', curriculum='CBC')
        stream = Stream.objects.create(school=school, class_obj=class_obj, name='A', code=f'S{suffix}')
        return Student.objects.create(
            school=school, admission_number=admission_number, first_name='Student', last_name=admission_number,
            parent_name='Parent', parent_phone='0722222222', class_obj=class_obj, stream=stream,
            enrollment_status='Active',
        )

    def _create_finance(self, school, staff, student, academic_year, term, invoice_amount, paid_amount, expense_amount, prefix):
        invoice = FeeInvoice.objects.create(
            school=school, invoice_number=f'{prefix}-INV', student=student, academic_year=academic_year,
            term=term, due_date=date(2026, 12, 1), status='sent',
            total_amount=Decimal(invoice_amount), paid_amount=Decimal(paid_amount), created_by=staff,
        )
        Payment.objects.create(
            school=school, transaction_reference=f'{prefix}-PAY', student=student, invoice=invoice,
            amount=Decimal(paid_amount), payment_method='cash', payment_channel='manual', status='completed',
            recorded_by=staff, payment_date='2026-11-01T12:00:00Z',
        )
        category, _ = ExpenseCategory.objects.get_or_create(name='Reporting Expense')
        Expense.objects.create(
            school=school, expense_number=f'{prefix}-EXP', title='Test expense', category=category,
            amount=Decimal(expense_amount), paid_amount=Decimal(expense_amount), status='paid',
            payee_name='Test payee', expense_date=date(2026, 11, 1), created_by=staff,
        )

    @staticmethod
    def _create_payroll(school, staff, academic_year, gross, prefix):
        run = PayrollRun.objects.create(
            run_number=f'{prefix}-RUN', academic_year=academic_year, month=11, status='paid',
            processed_by=staff, paid_at='2026-11-30T12:00:00Z', school=school,
            total_gross=Decimal(gross), total_deductions=Decimal('100.00'), total_net=Decimal(gross) - Decimal('100.00'),
        )
        salary = SalaryStructure.objects.create(
            staff=staff, effective_from=date(2026, 1, 1), basic_salary=Decimal(gross),
            payment_method='bank', school=school,
        )
        PayrollEntry.objects.create(
            payroll_run=run, staff=staff, salary_structure=salary,
            gross_salary=Decimal(gross), paye_tax=Decimal('10.00'), nhif_deduction=Decimal('10.00'),
            nssf_deduction=Decimal('10.00'), shaf_deduction=Decimal('10.00'), housing_levy=Decimal('10.00'),
            other_deductions=Decimal('10.00'), payment_status='completed',
        )

    @staticmethod
    def _create_budget(school, academic_year, term, amount, prefix):
        period = BudgetPeriod.objects.create(
            name=f'{prefix} Budget', school=school, academic_year=academic_year, term=term,
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )
        revenue = BudgetCategory.objects.create(name=f'{prefix} Revenue', type='revenue')
        BudgetLineItem.objects.create(
            budget_period=period, category=revenue, school=school,
            planned_amount=Decimal(amount), actual_amount=Decimal(amount),
        )
        return period

    def test_all_report_endpoints_exclude_other_school_data(self):
        for path in REPORT_PATHS:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'RPT-STU-002')
                self.assertNotContains(response, 'RPT-B')

        response = self.client.get('/api/v1/reports/fee-collection/')
        self.assertEqual(response.data['total_collected'], '30.00')
        response = self.client.get('/api/v1/reports/revenue-expenditure/')
        self.assertEqual(response.data['revenue'], '30.00')
        self.assertEqual(response.data['expenditure'], '950.00')
        response = self.client.get('/api/v1/reports/budget/summary/')
        self.assertEqual(response.data[0][1], '100.00')

    def test_budget_summary_does_not_select_foreign_period(self):
        foreign_period = BudgetPeriod.objects.get(school=self.other_school)
        response = self.client.get('/api/v1/reports/budget/summary/', {'budget_period': str(foreign_period.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0][1], '0.00')
        self.assertEqual(response.data[0][2], '0.00')

    def test_missing_school_assignment_is_denied(self):
        self.bursar.school = None
        self.bursar.save(update_fields=['school'])
        response = self.client.get('/api/v1/reports/fee-collection/')
        self.assertEqual(response.status_code, 403)

    def test_mismatched_request_school_is_denied(self):
        self.client.force_authenticate(self.bursar)
        response = self.client.get('/api/v1/reports/fee-collection/', HTTP_X_SCHOOL_ID=str(self.other_school.pk))
        self.assertEqual(response.status_code, 403)


class RevenueExpenditureReportTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.school = School.objects.create(
            name='Revenue Test School', code='RPT-003', subdomain='rpt-rev',
            phone='0700000002', email='revenue@example.com',
        )
        self.bursar = User.objects.create_user(
            username='revenue-bursar', password='private-test-password',
            role='bursar', school=self.school,
        )
        self.client.force_authenticate(self.bursar)
        self.staff = Staff.objects.create(
            school=self.school, tsc_number='RPT-STAFF-003', first_name='Test',
            last_name='Staff', tenure_type='Permanent', phone='0711111111',
        )
        self.academic_year = AcademicYear.objects.create(
            school=self.school, year=2026, start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )

    def test_report_sums_computed_payroll_net_pay(self):
        run = PayrollRun.objects.create(
            run_number='RPT-RUN-003', academic_year=self.academic_year, month=11,
            status='paid', processed_by=self.staff, paid_at='2026-11-30T12:00:00Z',
            school=self.school,
        )
        salary = SalaryStructure.objects.create(
            staff=self.staff, effective_from=date(2026, 1, 1), basic_salary=Decimal('1000.00'),
            payment_method='bank', school=self.school,
        )
        PayrollEntry.objects.create(
            payroll_run=run, staff=self.staff, salary_structure=salary,
            gross_salary=Decimal('1000.00'), paye_tax=Decimal('100.00'),
            nhif_deduction=Decimal('20.00'), nssf_deduction=Decimal('30.00'),
            shaf_deduction=Decimal('10.00'), housing_levy=Decimal('15.00'),
            other_deductions=Decimal('5.00'), payment_status='completed',
        )

        response = self.client.get('/api/v1/reports/revenue-expenditure/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {
            'revenue': '0.00',
            'expenditure': '820.00',
            'net': '-820.00',
        })
