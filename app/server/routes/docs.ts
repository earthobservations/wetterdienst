// `/docs` still serves Swagger UI, as it did before the documentation moved into the app (GH-3419): the same page as
// `/docs/rest-api/reference`, which is where it is linked now. Links to `/docs` that are out there (the app's own home page
// pointed here, and so does the README's section on the hosted instance) keep working until the documentation's home takes
// `/docs` over, and then this answers a redirect to the new address.
export { default } from './docs/rest-api/reference'
