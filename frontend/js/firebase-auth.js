(function () {
  const firebaseConfig = {
    apiKey: "AIzaSyBy-88hHMu7IRZkwccvB3wR2UObnVxdS_g",
    authDomain: "lumahotel-3058f.firebaseapp.com",
    projectId: "lumahotel-3058f",
    storageBucket: "lumahotel-3058f.firebasestorage.app",
    messagingSenderId: "113890291553",
    appId: "1:113890291553:web:0631fff64c9c6b8a31df20",
    measurementId: "G-QPC5W3F71K",
  };

  const ERROR_MESSAGES = {
    "auth/invalid-credential": "Invalid email or password.",
    "auth/wrong-password": "Invalid email or password.",
    "auth/user-not-found": "No account found with this email.",
    "auth/email-already-in-use": "An account with this email already exists.",
    "auth/weak-password": "Password must be at least 6 characters.",
    "auth/invalid-email": "Please enter a valid email address.",
    "auth/operation-not-allowed": "Email/Password sign-in is not enabled in Firebase Console.",
    "auth/too-many-requests": "Too many failed attempts. Please try again later.",
    "auth/network-request-failed": "Network error connecting to Firebase Auth.",
    "auth/popup-closed-by-user": "Google sign-in popup was closed.",
    "auth/popup-blocked": "Popup was blocked by your browser. Please allow popups and try again.",
    "auth/account-exists-with-different-credential": "An account already exists with this email using a different sign-in method.",
  };

  let authReadyPromise = null;

  if (window.firebase && typeof window.firebase.initializeApp === "function") {
    if (!window.firebase.apps.length) {
      window.firebase.initializeApp(firebaseConfig);
    }
    if (typeof window.firebase.auth === "function") {
      authReadyPromise = new Promise((resolve) => {
        const unsubscribe = window.firebase.auth().onAuthStateChanged(
          () => {
            unsubscribe();
            resolve();
          },
          () => {
            unsubscribe();
            resolve();
          }
        );
      });
    }
  }

  function isReady() {
    return Boolean(
      window.firebase &&
        window.firebase.apps &&
        window.firebase.apps.length > 0 &&
        typeof window.firebase.auth === "function"
    );
  }

  function formatAuthError(err) {
    if (err && err.code && ERROR_MESSAGES[err.code]) {
      return new Error(ERROR_MESSAGES[err.code]);
    }
    if (err && err.message) {
      return new Error(err.message);
    }
    return new Error("Firebase authentication failed.");
  }

  function requireAuth() {
    if (!isReady()) {
      throw new Error("Firebase Auth SDK failed to load. Check your network connection.");
    }
    return window.firebase.auth();
  }

  async function signInWithEmail(email, password) {
    const auth = requireAuth();
    try {
      const cred = await auth.signInWithEmailAndPassword(email, password);
      const idToken = await cred.user.getIdToken();
      return { idToken, user: cred.user };
    } catch (err) {
      throw formatAuthError(err);
    }
  }

  async function registerWithEmail(email, password, fullName) {
    const auth = requireAuth();
    try {
      const cred = await auth.createUserWithEmailAndPassword(email, password);
      if (fullName) {
        await cred.user.updateProfile({ displayName: fullName });
      }
      const idToken = await cred.user.getIdToken(true);
      return { idToken, user: cred.user };
    } catch (err) {
      throw formatAuthError(err);
    }
  }

  async function signInWithGoogle() {
    const auth = requireAuth();
    try {
      const provider = new window.firebase.auth.GoogleAuthProvider();
      provider.setCustomParameters({ prompt: "select_account" });
      const cred = await auth.signInWithPopup(provider);
      const idToken = await cred.user.getIdToken();
      return { idToken, user: cred.user };
    } catch (err) {
      throw formatAuthError(err);
    }
  }

  async function sendPasswordReset(email) {
    const auth = requireAuth();
    try {
      await auth.sendPasswordResetEmail(email);
    } catch (err) {
      throw formatAuthError(err);
    }
  }

  async function signOut() {
    if (!isReady()) return;
    await window.firebase.auth().signOut();
  }

  async function getFreshToken(forceRefresh = false) {
    if (!isReady()) return null;
    if (authReadyPromise) {
      await authReadyPromise;
    }
    const currentUser = window.firebase.auth().currentUser;
    if (!currentUser) return null;
    return currentUser.getIdToken(Boolean(forceRefresh));
  }

  window.StayFirebaseAuth = {
    isReady,
    signInWithEmail,
    registerWithEmail,
    signInWithGoogle,
    sendPasswordReset,
    signOut,
    getFreshToken,
  };
})();
