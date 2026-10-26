import {afterEach} from 'vitest';
import {cleanup,configure} from '@testing-library/react';

// findBy/waitFor resolve as soon as the UI is ready; the longer ceiling only
// keeps the suite stable when the machine is loaded (e.g. backend tests in parallel).
configure({asyncUtilTimeout:3000});
afterEach(()=>cleanup());
