export function App() {
  const appName = import.meta.env.VITE_APP_NAME || "Enterprise ERP";

  return (
    <main>
      <h1>{appName}</h1>
      <p>System skeleton initialized. UI modules will be implemented in Phase 8.</p>
    </main>
  );
}

export default App;
