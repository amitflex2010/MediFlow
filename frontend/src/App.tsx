import type { ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Shell } from './components/Shell'
import { EmptyState, Loading } from './components/ui'
import { AuthProvider, useAuth } from './lib/auth'
import type { Role } from './lib/nav'
import { Audit } from './pages/Audit'
import { LabTests } from './pages/LabTests'
import { Labs } from './pages/Labs'
import { MyReports } from './pages/MyReports'
import { ReportInbox } from './pages/ReportInbox'
import { MyTimeline, PatientTimeline } from './pages/Timeline'
import { HealthTrends } from './pages/HealthTrends'
import { Billing } from './pages/Billing'
import { BillingSetup } from './pages/BillingSetup'
import { InvoiceView } from './pages/InvoiceView'
import { MyBills } from './pages/MyBills'
import { Analytics } from './pages/Analytics'
import { Workload } from './pages/Workload'
import { VisitTrends } from './pages/VisitTrends'
import { Messages } from './pages/Messages'
import { Notifications } from './pages/Notifications'
import { NewInvoice } from './pages/NewInvoice'
import { Medicines } from './pages/Medicines'
import { MyPrescriptions } from './pages/MyPrescriptions'
import { Prescription } from './pages/Prescription'
import { Consultation } from './pages/Consultation'
import { Chart } from './pages/Chart'
import { AgentKeys } from './pages/AgentKeys'
import { Assistant } from './pages/Assistant'
import { FollowUpTasks } from './pages/FollowUpTasks'
import { RecordSharing } from './pages/RecordSharing'
import { Workspace } from './pages/Workspace'
import { FrontDesk } from './pages/FrontDesk'
import { QueuePage } from './pages/Queue'
import { Appointments } from './pages/Appointments'
import { BookAppointment } from './pages/BookAppointment'
import { StaffBooking } from './pages/StaffBooking'
import { ClinicEdit } from './pages/ClinicEdit'
import { Clinics } from './pages/Clinics'
import { DoctorDetail } from './pages/DoctorDetail'
import { Doctors } from './pages/Doctors'
import { Home } from './pages/Home'
import { Login } from './pages/Login'
import { MyProfiles } from './pages/MyProfiles'
import { Patients } from './pages/Patients'
import { Register } from './pages/Register'
import { ForgotPassword, SetPassword } from './pages/SetPassword'
import { Schedule } from './pages/Schedule'
import { Specializations } from './pages/Specializations'
import { Tenants } from './pages/Tenants'
import { Users } from './pages/Users'

export function Guard({ roles, children }: { roles?: Role[]; children: ReactNode }) {
  const { me, role, loading } = useAuth()
  if (loading) return <Loading />
  if (!me) return <Navigate to="/login" replace />
  if (roles && (!role || !roles.includes(role))) return <EmptyState title="Not authorised" hint="Your role cannot open this page." />
  return <>{children}</>
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
            <Route path="/activate" element={<SetPassword mode="activate" />} />
            <Route path="/forgot-password" element={<ForgotPassword />} />
            <Route path="/reset-password" element={<SetPassword mode="reset" />} />
            <Route path="/" element={<Guard><Home /></Guard>} />
            <Route path="/tenants" element={<Guard roles={['super_admin']}><Tenants /></Guard>} />
            <Route path="/clinics" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist']}><Clinics /></Guard>} />
            <Route path="/clinics/:id/edit" element={<Guard roles={['clinic_admin']}><ClinicEdit /></Guard>} />
            <Route path="/doctors" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist']}><Doctors /></Guard>} />
            <Route path="/doctors/:id" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist']}><DoctorDetail /></Guard>} />
            <Route path="/doctors/:id/schedule" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist']}><Schedule /></Guard>} />
            <Route path="/my/schedule" element={<Guard roles={['doctor']}><Schedule selfMode /></Guard>} />
            <Route path="/my/doctor" element={<Guard roles={['doctor']}><DoctorDetail selfMode /></Guard>} />
            <Route path="/specializations" element={<Guard roles={['clinic_admin', 'super_admin']}><Specializations /></Guard>} />
            <Route path="/workspace" element={<Guard roles={['doctor']}><Workspace /></Guard>} />
            <Route path="/workspace/:id/prescription" element={<Guard roles={['doctor']}><Prescription /></Guard>} />
            <Route path="/workspace/:id/labs" element={<Guard roles={['doctor']}><Labs /></Guard>} />
            <Route path="/reports" element={<Guard roles={['doctor']}><ReportInbox /></Guard>} />
            <Route path="/my/reports" element={<Guard roles={['patient']}><MyReports /></Guard>} />
            <Route path="/lab-tests" element={<Guard roles={['clinic_admin', 'super_admin']}><LabTests /></Guard>} />
            <Route path="/workspace/:id/timeline" element={<Guard roles={['doctor']}><PatientTimeline /></Guard>} />
            <Route path="/my/timeline" element={<Guard roles={['patient']}><MyTimeline /></Guard>} />
            <Route path="/billing" element={<Guard roles={['clinic_admin', 'receptionist']}><Billing /></Guard>} />
            <Route path="/billing/new" element={<Guard roles={['clinic_admin', 'receptionist']}><NewInvoice /></Guard>} />
            <Route path="/billing/setup" element={<Guard roles={['clinic_admin']}><BillingSetup /></Guard>} />
            <Route path="/billing/invoices/:id" element={<Guard roles={['clinic_admin', 'receptionist']}><InvoiceView /></Guard>} />
            <Route path="/my/bills" element={<Guard roles={['patient']}><MyBills /></Guard>} />
            <Route path="/messages" element={<Guard roles={['clinic_admin']}><Messages /></Guard>} />
            <Route path="/my/notifications" element={<Guard roles={['patient', 'clinic_admin', 'receptionist']}><Notifications /></Guard>} />
            <Route path="/analytics" element={<Guard roles={['clinic_admin']}><Analytics /></Guard>} />
            <Route path="/workload" element={<Guard roles={['doctor']}><Workload /></Guard>} />
            <Route path="/workspace/:id/trends" element={<Guard roles={['doctor']}><VisitTrends /></Guard>} />
            <Route path="/my/health" element={<Guard roles={['patient']}><HealthTrends /></Guard>} />
            <Route path="/medicines" element={<Guard roles={['clinic_admin', 'super_admin']}><Medicines /></Guard>} />
            <Route path="/my/prescriptions" element={<Guard roles={['patient']}><MyPrescriptions /></Guard>} />
            <Route path="/workspace/:id/consult" element={<Guard roles={['doctor']}><Consultation /></Guard>} />
            <Route path="/workspace/:id" element={<Guard roles={['doctor']}><Chart /></Guard>} />
            <Route path="/my/sharing" element={<Guard roles={['patient']}><RecordSharing /></Guard>} />
            <Route path="/my/assistant" element={<Guard roles={['patient']}><Assistant /></Guard>} />
            <Route path="/agents" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist', 'patient']}><AgentKeys /></Guard>} />
            <Route path="/tasks" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist']}><FollowUpTasks /></Guard>} />
            <Route path="/front-desk" element={<Guard roles={['clinic_admin', 'receptionist']}><FrontDesk /></Guard>} />
            <Route path="/queue" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist']}><QueuePage /></Guard>} />
            <Route path="/appointments" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist']}><Appointments /></Guard>} />
            <Route path="/appointments/new" element={<Guard roles={['clinic_admin', 'receptionist']}><StaffBooking /></Guard>} />
            <Route path="/book" element={<Guard roles={['patient']}><BookAppointment /></Guard>} />
            <Route path="/my/appointments" element={<Guard roles={['patient']}><Appointments /></Guard>} />
            <Route path="/patients" element={<Guard roles={['clinic_admin', 'doctor', 'receptionist']}><Patients /></Guard>} />
            <Route path="/my/profiles" element={<Guard roles={['patient']}><MyProfiles /></Guard>} />
            <Route path="/users" element={<Guard roles={['clinic_admin']}><Users /></Guard>} />
            <Route path="/audit" element={<Guard roles={['clinic_admin', 'super_admin']}><Audit /></Guard>} />
            <Route path="*" element={<EmptyState title="Page not found" />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
