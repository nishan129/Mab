import { registerHooks } from 'node:module';

// Component tests evaluate JSX in Node; styles are loaded by Next.js in the browser.
registerHooks({
  load(url, context, nextLoad) {
    if (url.endsWith('.css')) return { format: 'module', source: '', shortCircuit: true };
    return nextLoad(url, context);
  },
});
