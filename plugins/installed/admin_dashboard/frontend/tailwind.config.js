// The dashboard's Tailwind build. It replaces the Play CDN, which compiled
// classes in the browser and needed 'unsafe-eval' in the dashboard's CSP.
//
// Tailwind 3.4.17 with the default theme but for two things the panel sets for
// every app at once: type a step smaller, and the space between things (padding,
// margin, gap, space-*) multiplied by `--air`, which shell.css sets. Steps under 2
// hold a label to its field and stay; without the shell `--air` is 1. A class is in the stylesheet only
// when it appears whole in one of the files below: never build a class name
// from pieces ('bg-' + colour), in a template, in Python or in JavaScript.
const defaults = require('tailwindcss/defaultTheme');

const airy = Object.fromEntries(
  Object.entries(defaults.spacing).map(([step, size]) => [
    step,
    Number(step) >= 2 ? `calc(${size} * var(--air, 1))` : size,
  ]),
);

/** @type {import('tailwindcss').Config} */
module.exports = {
  theme: {
    extend: {
      padding: airy,
      margin: airy,
      gap: airy,
      space: airy,
      fontSize: {
        sm: ['.82rem', '1.25rem'],
        base: ['.94rem', '1.45rem'],
        lg: ['1.05rem', '1.6rem'],
        xl: ['1.16rem', '1.65rem'],
        '2xl': ['1.4rem', '1.85rem'],
        '3xl': ['1.75rem', '2.15rem'],
      },
    },
  },
  content: {
    relative: true,
    files: [
      // Every app's templates (dashboard pages, cards, panels, partials).
      '../../*/templates/**/*.html',
      '../../../templates/**/*.html',
      '../../../../core/**/templates/**/*.html',
      '../../../../templates/**/*.html',
      // Class names written in Python (form widgets, template tags, views).
      '../../*/**/*.py',
      '../../../*.py',
      '../../../../core/**/*.py',
      '!../../*/tests/**',
      '!../../*/migrations/**',
      '!../../../../core/**/tests/**',
      '!../../../../core/**/migrations/**',
      // Scripts that add classes in the browser. Built bundles and other people's
      // libraries are left out: their minified words read as classes nobody uses.
      '../../*/static/**/*.js',
      '../../../../core/**/static/**/*.js',
      '!../../*/static/**/*.bundle.js',
      '!../../*/static/**/vendor/**',
    ],
  },
};
