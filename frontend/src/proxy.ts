import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";

// Every studio page needs an account (all its data comes from the API). Signed-out visitors go to sign-in
// and come back here afterwards, instead of landing on a page full of "please sign in" errors.
const isStudio = createRouteMatcher(["/new(.*)", "/videos(.*)", "/ani-ai(.*)", "/library(.*)"]);

export default clerkMiddleware(async (auth, req) => {
  if (isStudio(req)) await auth.protect();
});

export const config = {
  matcher: [
    // Every page, but not Next internals or static files.
    "/((?!_next|[^?]*\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/(api|trpc)(.*)",
  ],
};
