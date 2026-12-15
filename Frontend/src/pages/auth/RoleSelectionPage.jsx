import React, { useRef, useState } from 'react';
import { Navigate, useParams, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { registerAccount } from '../../services/authService';
import AuthError from '../../components/common/AuthError';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { vehicleTypes } from '../../utils/deliveryState';
import { readable } from '../../utils/donationFields';

const inputClass = 'w-full min-w-0 px-4 py-3 rounded-xl border border-gray-200 dark:border-charcoal-medium bg-white dark:bg-charcoal-darker focus:ring-2 focus:ring-brand-dark/30 outline-none';

const publicRoles = { donor: 'DONOR', ngo: 'NGO', volunteer: 'VOLUNTEER' };
const labels = {
  full_name: 'Full Name',
  email: 'Email',
  phone: 'Phone',
  password: 'Password',
  confirm_password: 'Confirm Password',
  donor_type: 'Donor Type',
  organization_name: 'Organization Name',
  registration_number: 'Registration Number',
  ngo_type: 'NGO Type',
  beneficiary_group: 'Beneficiary Group',
  daily_capacity_meals: 'Daily Capacity (meals)',
  current_beneficiaries: 'Current Beneficiaries',
  vehicle_type: 'Vehicle Type',
  vehicle_capacity_kg: 'Vehicle Capacity (kg)',
};

function Field({ name, choices, choiceLabel = choice => choice, ...attributes }) {
  const id = `register-${name}`;
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-sm font-medium mb-2">{labels[name]}</label>
      {choices ? (
        <select id={id} name={name} className={inputClass} {...attributes}>
          <option value="">Select {labels[name].toLowerCase()}</option>
          {choices.map(choice => <option key={choice} value={choice}>{choiceLabel(choice)}</option>)}
        </select>
      ) : <input id={id} name={name} className={inputClass} {...attributes} />}
    </div>
  );
}

const mealCount = { type: 'number', min: 0, max: 2147483647, step: 1, required: true };

export default function RoleSelectionPage() {
  const { role } = useParams();
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const submitting = useRef(false);

  if (!Object.hasOwn(publicRoles, role)) return <Navigate to="/register" replace />;

  async function handleRegister(event) {
    event.preventDefault();
    if (submitting.current) return;
    const form = event.currentTarget;
    const payload = Object.fromEntries(new FormData(form));
    const { confirm_password: confirmation, password } = payload;
    delete payload.confirm_password;
    if (password !== confirmation) {
      setError({ message: 'Passwords do not match.' });
      return;
    }
    for (const name of Object.keys(payload)) {
      if (name === 'password') continue;
      payload[name] = payload[name].trim();
      if (!payload[name] && !form.elements.namedItem(name).required) delete payload[name];
    }
    for (const name of ['daily_capacity_meals', 'current_beneficiaries', 'vehicle_capacity_kg']) {
      if (Object.hasOwn(payload, name)) payload[name] = Number(payload[name]);
    }
    payload.role = publicRoles[role];

    submitting.current = true;
    setError(null);
    setLoading(true);
    try {
      await registerAccount(payload);
      form.reset();
      navigate('/login', { replace: true, state: { registered: true } });
    } catch (failure) {
      setError(failure);
    } finally {
      form.elements.password.value = '';
      form.elements.confirm_password.value = '';
      submitting.current = false;
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-8 bg-cream dark:bg-charcoal-darkest">
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }} className="w-full max-w-lg">
        <Card className="p-8">
          <h2 className="text-2xl font-bold mb-2 capitalize">{role} Registration</h2>
          <p className="text-sm text-gray-500 mb-6">Create your account. Your profile starts unverified.</p>

          <form key={role} onSubmit={handleRegister} aria-busy={loading} className="space-y-4">
            <fieldset disabled={loading} className="space-y-4">
              <Field name="full_name" autoComplete="name" required minLength={2} maxLength={150} />
              <Field name="email" type="email" autoComplete="email" required maxLength={255} placeholder="you@example.com" />
              <Field name="phone" type="tel" autoComplete="tel" maxLength={20} />
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Field name="password" type="password" autoComplete="new-password" required minLength={8} maxLength={128} />
                <Field name="confirm_password" type="password" autoComplete="new-password" required minLength={8} maxLength={128} />
              </div>
              {role === 'donor' && (
                <>
                  <Field name="donor_type" required choices={['Individual', 'Restaurant', 'Hotel', 'Grocery', 'Other']} />
                  <Field name="organization_name" autoComplete="organization" minLength={2} maxLength={150} />
                </>
              )}
              {role === 'ngo' && (
                <>
                  <Field name="organization_name" autoComplete="organization" required minLength={2} maxLength={150} />
                  <Field name="registration_number" maxLength={100} />
                  <Field name="ngo_type" required choices={['Shelter', 'Soup Kitchen', 'Food Bank', 'Other']} />
                  <Field name="beneficiary_group" required maxLength={50} />
                  <Field name="daily_capacity_meals" {...mealCount} />
                  <Field name="current_beneficiaries" {...mealCount} />
                </>
              )}
              {role === 'volunteer' && (
                <>
                  <Field name="vehicle_type" choices={vehicleTypes} choiceLabel={readable} />
                  <Field name="vehicle_capacity_kg" type="number" min={0} max={99999999.99} step="0.01" />
                </>
              )}
            </fieldset>
            <AuthError error={error} labels={labels}
              className="rounded-xl border border-rose-500/20 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-400" />
            <Button type="submit" className="w-full mt-6" disabled={loading}>
              {loading ? 'Creating Account...' : 'Complete Registration'}
            </Button>
          </form>
        </Card>
      </motion.div>
    </div>
  );
}
