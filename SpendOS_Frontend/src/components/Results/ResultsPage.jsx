import React, { useState } from "react";
import { useLocation, useNavigate, Navigate } from "react-router-dom";
import VendorRankings from "./VendorRankings";
import ScoreBreakdown from "./ScoreBreakdown";
import AIExplanation from "./AIExplanation";
import { ArrowLeft, Download, Info, Loader2 } from "lucide-react";
import { procurementService } from "../../services/procurementService";

export default function ResultsPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const session = location.state?.session;

  const [activeTab, setActiveTab] = useState("rankings");
  const [isExporting, setIsExporting] = useState(false);

  const handleExport = async () => {
    if (isExporting) return;
    
    setIsExporting(true);
    try {
      await procurementService.exportResults(session.id);
      // Fallback notification since react-hot-toast is missing
      console.log("Results exported successfully");
    } catch (error) {
      console.error("Export failed:", error);
      alert("Failed to export results. Please check the console for details.");
    } finally {
      setIsExporting(false);
    }
  };

  // If navigated directly without session state, redirect back
  if (!session || !session.results) {
    return <Navigate to="/dashboard" replace />;
  }

  const results = session.results;

  return (
    <div className="max-w-7xl mx-auto pb-12 animate-fade-in">
      {/* Header Bar */}
      <div className="mb-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <button
            onClick={() => navigate("/dashboard")}
            className="flex items-center text-sm font-medium text-gray-500 hover:text-brand-600 mb-2 transition-colors"
          >
            <ArrowLeft className="w-4 h-4 mr-1" /> Back to Dashboard
          </button>
          <h1 className="text-3xl font-extrabold text-gray-900 flex items-center tracking-tight">
            Analysis Results
          </h1>
          <p className="mt-1 text-sm font-medium text-brand-600 flex items-center uppercase tracking-widest gap-2">
            <span>{session.product_name}</span>
            <span className="text-gray-300">•</span>
            <span>{session.category}</span>
          </p>
        </div>

        <button
          onClick={handleExport}
          disabled={isExporting}
          className="inline-flex items-center px-4 py-2 border border-transparent text-sm font-semibold rounded-lg shadow-sm text-white bg-brand-600 hover:bg-brand-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-brand-500 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
        >
          {isExporting ? (
            <>
              <Loader2 className="w-4 h-4 mr-2 animate-spin" />
              Exporting...
            </>
          ) : (
            <>
              <Download className="w-4 h-4 mr-2" />
              Download CSV
            </>
          )}
        </button>
      </div>

      {/* Tabs Layout */}
      <div className="bg-white rounded-t-xl shadow-sm border-b border-gray-200">
        <nav className="-mb-px flex space-x-8 px-6 overflow-x-auto" aria-label="Tabs">
          {[
            { id: "rankings", name: "Vendor Rankings" },
            { id: "breakdown", name: "Metrics Breakdown" },
            { id: "ai", name: "AI Recommendation" },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`
                whitespace-nowrap flex py-4 px-1 border-b-2 font-medium text-sm transition-colors
                ${
                  activeTab === tab.id
                    ? "border-brand-500 text-brand-600"
                    : "border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300"
                }
              `}
            >
              {tab.name}
            </button>
          ))}
        </nav>
      </div>

      {/* Content Area */}
      <div className="p-6 sm:p-8 bg-white/50 border border-t-0 border-gray-200 rounded-b-xl min-h-[500px] shadow-sm backdrop-blur-md">
        <p className="mb-6 flex items-start text-sm text-gray-600">
          <Info className="w-4 h-4 mr-2 mt-0.5 flex-shrink-0 text-brand-600" />
          <span>
            Vendors come from web search. Scores and details such as delivery
            rates, revenue and years in business are AI estimates, so check them
            with the vendor before you order.
          </span>
        </p>
        {activeTab === "rankings" && (
          <VendorRankings vendors={results.ranked_vendors} />
        )}
        {activeTab === "breakdown" && <ScoreBreakdown results={results} />}
        {activeTab === "ai" && (
          <AIExplanation explanation={results.ai_explanation} />
        )}
      </div>
    </div>
  );
}
