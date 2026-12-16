/** Record types, as the API names them. */
export const RECORD_TYPES: [string, string][] = [
  ['visits', 'Visits'], ['consultations', 'Consultations'], ['prescriptions', 'Prescriptions'], ['reports', 'Lab and diagnostic reports'],
  ['documents', 'Documents you uploaded'], ['allergies', 'Allergies'], ['conditions', 'Conditions'], ['medications', 'Medications'],
  ['procedures', 'Surgeries and procedures'], ['vaccinations', 'Vaccinations'], ['vitals', 'Vitals'],
]

export const typeLabel = (key: string) => RECORD_TYPES.find(([k]) => k === key)?.[1] ?? key
