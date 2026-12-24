import { Component, ErrorInfo, ReactNode } from "react";
import { RotateCw } from "lucide-react";
import { Button, InlineAlert } from "./ui/primitives";

interface Props {
  children: ReactNode;
  fallbackTitle?: string;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  public state: State = { hasError: false, error: null };

  public static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("Uncaught error caught by ErrorBoundary:", error, errorInfo);
  }

  private handleReset = () => {
    this.setState({ hasError: false, error: null });
  };

  public render() {
    if (this.state.hasError) {
      return (
        <div className="p-6 max-w-[680px]">
          <InlineAlert
            tone="error"
            title={this.props.fallbackTitle || "Unexpected rendering error"}
            description={
              <div className="mt-2 flex flex-col gap-3">
                <pre
                  className="font-mono whitespace-pre-wrap rounded-[5px] border p-2.5 text-[11.5px]"
                  style={{
                    background: "var(--bg-canvas)",
                    borderColor: "var(--border-hairline)",
                    color: "var(--text-primary)",
                  }}
                >
                  {this.state.error?.message || String(this.state.error)}
                </pre>
                <div>
                  <Button icon={<RotateCw size={12} />} onClick={this.handleReset}>
                    Try again
                  </Button>
                </div>
              </div>
            }
          />
        </div>
      );
    }
    return this.props.children;
  }
}
