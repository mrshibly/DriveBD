import { render, screen, fireEvent } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import App from './App';

vi.mock('maplibre-gl', () => {
  class MockMap {
    addControl = vi.fn();
    on = vi.fn();
    once = vi.fn();
    remove = vi.fn();
    isStyleLoaded = vi.fn(() => true);
    getSource = vi.fn(() => ({ setData: vi.fn() }));
    addSource = vi.fn();
    addLayer = vi.fn();
    flyTo = vi.fn();
  }
  class MockNavigationControl {}
  return {
    default: {
      Map: MockMap,
      NavigationControl: MockNavigationControl,
    },
  };
});

describe('App', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [],
    } as Response);
  });

  it('renders brand, map controls, OSM attribution, and 5 curated Bangladesh maps', () => {
    render(<App />);

    expect(screen.getByText('DrivBD')).toBeInTheDocument();
    expect(screen.getByText('© OpenStreetMap contributors')).toBeInTheDocument();

    expect(screen.getByText('Dhaka–Chattogram Highway')).toBeInTheDocument();
    expect(screen.getByText('Padma Bridge Expressway')).toBeInTheDocument();
    expect(screen.getByText('Hatirjheel')).toBeInTheDocument();
    expect(screen.getByText("Marine Drive Cox's Bazar")).toBeInTheDocument();
    expect(screen.getByText('Dhaka Airport Road')).toBeInTheDocument();
  });

  it('toggles between English and Bangla UI', () => {
    render(<App />);

    const langBtn = screen.getByRole('button', { name: /toggle language/i });
    expect(screen.getByText('Build Options')).toBeInTheDocument();

    fireEvent.click(langBtn);
    expect(screen.getByText('বিল্ড অপশন')).toBeInTheDocument();

    fireEvent.click(langBtn);
    expect(screen.getByText('Build Options')).toBeInTheDocument();
  });

  it('loads a curated preset onto the map and updates map name & metrics', () => {
    render(<App />);

    const loadButtons = screen.getAllByRole('button', { name: 'Load on Map' });
    fireEvent.click(loadButtons[2]); // Hatirjheel (area mode)

    const mapNameInput = screen.getByLabelText('Map Name') as HTMLInputElement;
    expect(mapNameInput.value).toBe('Hatirjheel_Dhaka');
    expect(screen.getByText(/\/ 36 km²/)).toBeInTheDocument();
  });

  it('validates map name input and disables invalid names', () => {
    render(<App />);

    const mapNameInput = screen.getByLabelText('Map Name');
    fireEvent.change(mapNameInput, { target: { value: 'invalid name!' } });

    expect(
      screen.getByText('Invalid map name (use 3–40 letters, numbers, or _).'),
    ).toBeInTheDocument();
  });

  it('shows all 6 build option toggles checked by default and Assetto Corsa coming soon', () => {
    render(<App />);

    const checkboxes = screen.getAllByRole('checkbox');
    expect(checkboxes).toHaveLength(6);
    checkboxes.forEach((cb) => {
      expect(cb).toBeChecked();
    });

    expect(screen.getByText('BeamNG.drive')).toBeInTheDocument();
    expect(screen.getByText('Assetto Corsa (Coming soon)')).toBeInTheDocument();
  });
});
