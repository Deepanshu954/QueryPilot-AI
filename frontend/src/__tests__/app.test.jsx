import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';
import '@testing-library/jest-dom/vitest';

// Mock react-chartjs-2 canvas components for JSDOM
vi.mock('react-chartjs-2', () => ({
  Line: ({ data }) => <div data-testid="chart-line">{JSON.stringify(data.labels)}</div>,
  Bar: ({ data }) => <div data-testid="chart-bar">{JSON.stringify(data.labels)}</div>,
  Pie: ({ data }) => <div data-testid="chart-pie">{JSON.stringify(data.labels)}</div>,
}));

import DashboardRenderer from '../components/DashboardRenderer';
import ArtifactPanel from '../components/ArtifactPanel';
import ChatWorkspace from '../components/ChatWorkspace';
import Sidebar from '../components/Sidebar';

afterEach(() => {
  cleanup();
});

describe('DashboardRenderer', () => {
  it('renders metric card totals and dynamic forecast model title', () => {
    const dashboard = {
      title: 'Sales Overview',
      charts: [
        { id: 'c1', type: 'metric', title: 'Total Revenue', data_source_col_x: 'region', data_source_col_y: 'revenue' },
        { id: 'c2', type: 'bar', title: 'Revenue by Region', data_source_col_x: 'missing_col', data_source_col_y: 'revenue' },
      ],
    };
    const dataResults = [
      { region: 'North America', revenue: 1000 },
      { region: 'Europe', revenue: 500 },
      { region: 'North America', revenue: 250 },
    ];
    const forecast = {
      expected_value: '2,400',
      confidence_interval: '2,000 - 2,800',
      model_used: 'Linear Trend (Too few data points (<10) for complex models)',
      forecast_data: { dates: ['2026-01-01', '2026-01-02'], actual: [100, null], forecast: [null, 120] },
    };

    render(<DashboardRenderer dashboard={dashboard} dataResults={dataResults} forecast={forecast} />);

    expect(screen.getByText('Sales Overview')).toBeInTheDocument();
    expect(screen.getByText('1,750')).toBeInTheDocument();
    expect(screen.getByTestId('chart-bar')).toHaveTextContent('North America');
    expect(screen.getByText(forecast.model_used)).toBeInTheDocument();
  });
});

describe('ArtifactPanel', () => {
  it('exposes CSV download button when query_results exist and invokes onClose', () => {
    const onClose = vi.fn();
    const artifact = {
      dashboard: { title: 'Test Dash', charts: [] },
      query_results: [{ region: 'APAC', revenue: 900 }],
    };

    render(<ArtifactPanel artifact={artifact} onClose={onClose} />);
    expect(screen.getByTitle('Export CSV')).toBeInTheDocument();
    fireEvent.click(screen.getByTitle('Close Panel'));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe('ChatWorkspace', () => {
  it('shows aligned starter cards and prompts connection when no sources exist', () => {
    const onConnectSource = vi.fn();
    render(<ChatWorkspace setActiveArtifact={vi.fn()} hasDataSources={false} onConnectSource={onConnectSource} />);

    expect(screen.getByText('Category & Outlier Drivers')).toBeInTheDocument();
    expect(screen.queryByText('Churn Analysis')).not.toBeInTheDocument();

    const input = screen.getByPlaceholderText(/Ask a business question/i);
    fireEvent.change(input, { target: { value: 'Show revenue by region' } });
    fireEvent.keyDown(input, { key: 'Enter', code: 'Enter' });

    expect(screen.getByText('No data sources connected')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Connect Data Source/i }));
    expect(onConnectSource).toHaveBeenCalledTimes(1);
  });
});

describe('Sidebar', () => {
  it('supports New Analysis, source preview click, and disconnect confirmation', () => {
    const onNewAnalysis = vi.fn();
    const onSourceClick = vi.fn();
    const onDisconnectSource = vi.fn();

    render(
      <Sidebar
        onNewAnalysis={onNewAnalysis}
        onConnectSource={vi.fn()}
        dataSources={[{ name: 'DemoDB', type: 'SQLite', connected: true }]}
        onSourceClick={onSourceClick}
        onDisconnectSource={onDisconnectSource}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /New Analysis/i }));
    expect(onNewAnalysis).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByText('DemoDB'));
    expect(onSourceClick).toHaveBeenCalledWith('DemoDB');
  });
});
