/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        glass: '#EDF1F3',
        slide: '#FAFBFB',
        rule: '#D5DCE1',
        ink: { DEFAULT: '#172033', soft: '#3A4458', muted: '#5B6578', faint: '#8A93A3' },
        dapi: { DEFAULT: '#2F4BD8', dark: '#2339AE', tint: '#E6EAFB' },
        gfp: { DEFAULT: '#2FA866', dark: '#1F7D4A', tint: '#E3F4EA' },
        flag: { DEFAULT: '#C77A12', tint: '#FBF0DF' },
        alert: { DEFAULT: '#C2412D', tint: '#FBE8E4' },
        scope: '#0C1410',
      },
      fontFamily: { sans: ['"Instrument Sans Variable"', 'system-ui', 'sans-serif'] },
      fontSize: { display: ['3.25rem', { lineHeight: '1.05', letterSpacing: '-0.025em' }] },
      borderRadius: { slide: '4px' },
    },
  },
  plugins: [],
}
