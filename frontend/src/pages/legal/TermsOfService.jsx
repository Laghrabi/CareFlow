import LegalPage from "./LegalPage";

export default function TermsOfService() {
  return (
    <LegalPage title="Terms of Service">
      <p>
        CareFlow is an educational project that simulates how hospital staff
        coordinate patient cases, assign tasks and track work across departments.
      </p>
      <section>
        <h2>Registration and staff roles</h2>
        <p>
          When registering, select your department and request a Doctor or Nurse
          role. An administrator must approve your request before you
          can sign in. Administrators should verify the requested role and
          department before granting access.
        </p>
      </section>
      <section>
        <h2>Cases and departmental handoffs</h2>
        <p>
          Create cases only for a lead department you belong to. Assign the
          first task to a staff member in the department responsible for it.
          Keep your assigned tasks up to date and report blockers so other
          departments know when work is delayed.
        </p>
      </section>
      <section>
        <h2>Patient information and confidentiality</h2>
        <p>
          Use fictional patient and staff data for testing and demonstrations.
          Never enter real patient names, identifiers or medical records in
          cases, tasks or comments. Share case details only with staff involved
          in the work.
        </p>
      </section>
      <section>
        <h2>Acceptable use and account security</h2>
        <p>
          Use your own account, keep your password private and sign out on
          shared devices. Do not bypass access controls, impersonate staff or
          change records outside your responsibilities. Report suspected
          account misuse to an administrator.
        </p>
      </section>
      <section>
        <h2>Clinical limits</h2>
        <p>
          CareFlow supports coordination only. Do not use it to diagnose
          patients, choose treatments or manage emergencies. For urgent
          situations, follow your hospital’s emergency procedures.
        </p>
      </section>
    </LegalPage>
  );
}
