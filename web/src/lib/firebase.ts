// The parts of the Firebase SDK used here: it comes from Google's CDN, not from npm.
export interface FirebaseUser {
  email: string; displayName?: string | null; emailVerified: boolean; providerData: {providerId: string}[];
  getIdToken(refresh?: boolean): Promise<string>; getIdTokenResult(): Promise<{signInProvider: string | null; claims: {email_verified?: boolean}}>; reload(): Promise<void>;
}
export interface Auth { languageCode: string | null; currentUser: FirebaseUser | null; authStateReady(): Promise<void> }
export interface FirebaseApp { container?: {providers?: Map<string, unknown>} }
export interface AppModule { initializeApp(config: object): FirebaseApp }
interface Google { setCustomParameters(p: Record<string, string>): void }
type Signed = Promise<{user: FirebaseUser}>;
export interface AuthModule {
  getAuth(app: FirebaseApp): Auth; signOut(auth: Auth): Promise<void>; setPersistence(auth: Auth, kind: object): Promise<void>; indexedDBLocalPersistence: object; browserSessionPersistence: object; onAuthStateChanged(auth: Auth, fn: (user: FirebaseUser | null) => void): void;
  GoogleAuthProvider: new () => Google; EmailAuthProvider: {credential(email: string, password: string): object};
  signInWithPopup(auth: Auth, provider: Google): Signed; signInWithEmailAndPassword(auth: Auth, email: string, password: string): Signed; createUserWithEmailAndPassword(auth: Auth, email: string, password: string): Signed;
  reauthenticateWithPopup(user: FirebaseUser, provider: Google): Signed; reauthenticateWithCredential(user: FirebaseUser, credential: object): Signed;
  sendEmailVerification(user: FirebaseUser): Promise<void>; sendPasswordResetEmail(auth: Auth, email: string): Promise<void>; updatePassword(user: FirebaseUser, password: string): Promise<void>; deleteUser(user: FirebaseUser): Promise<void>;
}
/** Errors of the SDK have a code. */
export type Failure = Error & {code?: string};
